from collections import deque
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
import websocket

from utils.settings import settings


class CassandraServerError(Exception):
    """Ошибка, возвращённая Cassandra API."""


class CassandraClient:
    """
    Синхронный клиент Cassandra REST + SignalR WebSocket API,
    совместимый по интерфейсу с CscalpClient для CSTrader и OnlineSimTrader.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        email: Optional[str] = None,
        password: Optional[str] = None,
        trade_account: Optional[str] = None,
        default_board: int = 0,
        default_suffix: str = "@TQBR",
        timeout: float = 10.0,
        max_retries: int = 3,
    ):
        self.base_url = (base_url or settings.cassandra_base_url).rstrip("/")
        self.email = email or settings.cassandra_email
        self.password = password or settings.cassandra_password
        self.trade_account = trade_account or settings.cassandra_trade_account
        self.default_board = default_board
        self.default_suffix = default_suffix
        self.timeout = timeout
        self.max_retries = max_retries

        self.session = requests.Session()
        self._access_token: Optional[str] = None
        self._refresh_token: Optional[str] = None

        self._sec_cache: Dict[str, Dict[str, Any]] = {}
        self._sec_id_to_ticker: Dict[str, str] = {}
        self._candles_cache: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

        self._ticks_lock = threading.Lock()
        self._ticks_buffers: Dict[str, deque] = {}
        self._ticks_max_len = 5000
        self._ws_app: Optional[websocket.WebSocketApp] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._ws_stop = threading.Event()
        self._ws_connected = threading.Event()
        self._ws_inv_id = 0
        self._ws_subscribed: set[str] = set()

        self._candles_last_fetch: Dict[Tuple[str, int], float] = {}
        self.candles_ttl_sec: float = 5.0

        if self.email and self.password:
            self.login(self.email, self.password)

    def close(self) -> None:
        self._ws_stop.set()
        if self._ws_app is not None:
            try:
                self._ws_app.close()
            except Exception:
                pass
        self.session.close()

    # --- Авторизация и HTTP ---

    @staticmethod
    def _extract_str(obj: Dict[str, Any], *names: str) -> Optional[str]:
        lowered = {k.lower(): v for k, v in obj.items()}
        for name in names:
            val = lowered.get(name.lower())
            if isinstance(val, str):
                return val
        return None

    def _apply_tokens(self, payload: Dict[str, Any], require_access: bool) -> None:
        root = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        access = self._extract_str(root, "accessToken", "token")
        refresh = self._extract_str(root, "refreshToken")

        if require_access and not access:
            raise CassandraServerError(f"Не удалось найти accessToken в ответе: {payload}")

        if access:
            self._access_token = access
            self.session.headers["Authorization"] = f"Bearer {access}"
        if refresh:
            self._refresh_token = refresh

    def login(self, email: str, password: str) -> Dict[str, Any]:
        self.email = email
        self.password = password
        resp = self.session.post(
            f"{self.base_url}/api/Authentication/login",
            json={"email": email, "password": password, "dpopJwk": None},
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise CassandraServerError(f"Ошибка авторизации HTTP {resp.status_code}: {resp.text}")
        data = resp.json()
        self._apply_tokens(data, require_access=True)
        return data

    def refresh(self) -> Dict[str, Any]:
        if not self._access_token or not self._refresh_token:
            return self.login(self.email, self.password)
        resp = self.session.post(
            f"{self.base_url}/api/Authentication/refresh",
            json={
                "accessToken": self._access_token,
                "refreshToken": self._refresh_token,
            },
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            return self.login(self.email, self.password)
        data = resp.json()
        self._apply_tokens(data, require_access=False)
        return data

    def _request(self, method: str, endpoint: str, **kwargs) -> Any:
        url = f"{self.base_url}{endpoint}"
        refreshed = False

        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as err:
                if attempt < self.max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise CassandraServerError(f"Сетевая ошибка/таймаут {endpoint}: {err}") from err

            if resp.status_code == 401 and not refreshed:
                refreshed = True
                self.refresh()
                continue

            is_rate_limited = resp.status_code == 429 or (
                resp.status_code == 400 and "toomanyrequests" in resp.text.lower()
            )
            if is_rate_limited and attempt < self.max_retries:
                time.sleep(1.5 * (attempt + 1))
                continue

            if resp.status_code >= 400:
                raise CassandraServerError(f"HTTP {resp.status_code} {endpoint}: {resp.text}")

            if not resp.content:
                return None
            try:
                return resp.json()
            except ValueError:
                return resp.text

        raise CassandraServerError(f"Превышено число повторов: {method} {endpoint}")


    # --- Масштабирование цен (10 ** (-decimals)) и справочник ---

    @staticmethod
    def _price_scale(decimals: int) -> Decimal:
        return Decimal(10) ** (-int(decimals))

    @staticmethod
    def _price_to_steps(price_rub: float, step: float, decimals: int = 2) -> int:
        rub = Decimal(str(price_rub))
        st = Decimal(str(step))
        snapped = (rub / st).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * st
        scale = Decimal(10) ** (-int(decimals))
        return int((snapped / scale).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    @staticmethod
    def _steps_to_price(raw_price: float, step: float, decimals: int) -> float:
        scale = Decimal(10) ** (-int(decimals))
        return round(float(Decimal(str(raw_price)) * scale), int(decimals))

    @staticmethod
    def _board_for_slot(slot: str) -> int:
        low = slot.lower()
        if "forts" in low or "fut" in low:
            return 1
        if "curr" in low or "fx" in low:
            return 2
        return 0

    def init_instruments(
        self, tickers: List[str], board: Optional[int] = None
    ) -> Dict[str, Dict[str, Any]]:
        """Загружает метаданные тикеров и строит карту TICKER -> TICKER@SUFF."""
        target_board = self.default_board if board is None else board
        result: Dict[str, Dict[str, Any]] = {}

        for raw_ticker in tickers:
            clean = raw_ticker.split("@")[0].strip()
            items = self._request("GET", f"/Security/find/{target_board}/{clean}") or []
            matched = None

            if target_board == 0:
                expected_id = f"{clean.upper()}{self.default_suffix.upper()}"
                for item in items:
                    sec_id = str(item.get("securityId", "")).upper()
                    if sec_id == expected_id:
                        matched = item
                        break

            if matched is None:
                for item in items:
                    sec_id = str(item.get("securityId", "")).upper()
                    isin = str(item.get("isin", "")).upper()
                    if isin == clean.upper() or sec_id.startswith(f"{clean.upper()}@"):
                        matched = item
                        break

            if matched is None and items:
                matched = items[0]

            if matched:
                sec_id = str(matched.get("securityId") or f"{clean}{self.default_suffix}")
                step = float(matched.get("priceStep") or 0.01)
                decimals = int(
                    matched.get("decimals") if matched.get("decimals") is not None else 2
                )
                lot = float(matched.get("lot") or 1.0)
                meta = {
                    "securityId": sec_id,
                    "step": step,
                    "decimals": decimals,
                    "lot": lot,
                    "board": int(matched.get("board", target_board)),
                }
            else:
                sec_id = raw_ticker if "@" in raw_ticker else f"{clean}{self.default_suffix}"
                meta = {
                    "securityId": sec_id,
                    "step": 0.01,
                    "decimals": 2,
                    "lot": 1.0,
                    "board": target_board,
                }

            self._sec_cache[clean] = meta
            self._sec_cache[sec_id] = meta
            self._sec_id_to_ticker[sec_id] = clean
            result[clean] = meta

        return result

    def _resolve_meta(self, ticker: str, slot: str = "") -> Dict[str, Any]:
        if ticker in self._sec_cache:
            return self._sec_cache[ticker]
        clean = ticker.split("@")[0].strip()
        if clean in self._sec_cache:
            return self._sec_cache[clean]
        board = self._board_for_slot(slot) if slot else self.default_board
        return self.init_instruments([ticker], board=board)[clean]

    def resolve_security_id(self, ticker: str, slot: str = "") -> str:
        if "@" in ticker:
            return ticker
        return self._resolve_meta(ticker, slot=slot)["securityId"]

    # --- SignalR WebSocket для ленты тиков (/hubs/marketdata) ---

    def _ensure_marketdata_ws(self) -> None:
        if self._ws_thread is not None and self._ws_thread.is_alive():
            return
        if not self._access_token:
            return

        self._ws_stop.clear()
        self._ws_connected.clear()
        ws_base = self.base_url.replace("https://", "wss://").replace("http://", "ws://")
        ws_url = f"{ws_base}/hubs/marketdata?access_token={self._access_token}"

        def on_open(ws):
            ws.send(json.dumps({"protocol": "json", "version": 1}) + "\x1e")

        def on_message(ws, message: str):
            for raw_frame in message.split("\x1e"):
                if not raw_frame:
                    continue
                try:
                    msg = json.loads(raw_frame)
                except ValueError:
                    continue

                if msg == {}:
                    self._ws_connected.set()
                    if self._ws_subscribed:
                        self._send_ticks_subscription(ws, sorted(self._ws_subscribed))
                    continue

                if msg.get("type") == 6:
                    ws.send('{"type":6}\x1e')
                    continue

                if msg.get("type") == 1 and msg.get("target") == "Tick":
                    self._handle_tick_event(msg.get("arguments") or [])

        def on_close(ws, *_args):
            self._ws_connected.clear()

        def run_loop():
            while not self._ws_stop.is_set():
                ws_app = websocket.WebSocketApp(
                    ws_url,
                    on_open=on_open,
                    on_message=on_message,
                    on_close=on_close,
                )
                self._ws_app = ws_app
                ws_app.run_forever(ping_interval=15, ping_timeout=10)
                if not self._ws_stop.is_set():
                    time.sleep(2.0)

        self._ws_thread = threading.Thread(target=run_loop, daemon=True)
        self._ws_thread.start()
        self._ws_connected.wait(timeout=5.0)

    def _send_ticks_subscription(self, ws, sec_ids: List[str]) -> None:
        if not sec_ids:
            return
        self._ws_inv_id += 1
        sub_items = [
            {"Type": "Ticks", "SecurityId": sec_id, "Scale": 1}
            for sec_id in sec_ids
        ]
        frame = {
            "arguments": [sub_items],
            "invocationId": str(self._ws_inv_id),
            "target": "SubscribeMany",
            "type": 1,
        }
        ws.send(json.dumps(frame, separators=(",", ":")) + "\x1e")

    def _handle_tick_event(self, arguments: List[Any]) -> None:
        for arg in arguments:
            if not isinstance(arg, dict):
                continue
            ticks = arg.get("d") or []
            for tk in ticks:
                sec_id = tk.get("securityId")
                if not sec_id:
                    continue
                meta = self._sec_cache.get(sec_id) or {"step": 0.01, "decimals": 2}
                decimals = int(meta["decimals"])
                scale_dec = self._price_scale(decimals)
                price = round(float(Decimal(str(tk.get("p", 0))) * scale_dec), decimals)
                vol = float(tk.get("v", 0))
                row = {
                    "time": pd.to_datetime(int(tk["t"]), unit="ms"),
                    "price": price,
                    "amount": vol,
                    "volume": vol,
                    "side": tk.get("s"),
                }
                with self._ticks_lock:
                    buf = self._ticks_buffers.setdefault(
                        sec_id, deque(maxlen=self._ticks_max_len)
                    )
                    buf.append(row)

    # --- Управление и подписка (совместимо с CscalpClient) ---

    def status(self) -> List[Dict[str, Any]]:
        ready = bool(self._access_token)
        return [{"alias": "Cassandra", "isReady": ready, "isConnected": ready}]

    def wait_until_ready(self, slots: List[str], timeout_sec: float = 30.0) -> None:
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if not self._access_token and self.email and self.password:
                self.login(self.email, self.password)
            if self._access_token:
                return
            time.sleep(0.2)
        raise TimeoutError(
            f"CassandraClient не авторизовался для слотов {slots} за {timeout_sec} сек."
        )

    def subscribe(self, slot: str, tickers: List[str]) -> Dict[str, str]:
        board = self._board_for_slot(slot)
        meta_map = self.init_instruments(tickers, board=board)
        sec_ids = [meta_map[t.split("@")[0].strip()]["securityId"] for t in tickers]
        self._ws_subscribed.update(sec_ids)
        self._ensure_marketdata_ws()
        if self._ws_app and self._ws_connected.is_set():
            self._send_ticks_subscription(self._ws_app, sec_ids)
        return {t: meta_map[t.split("@")[0].strip()]["securityId"] for t in tickers}

    # --- Рыночные данные ---

    @classmethod
    def _parse_compact_side(
        cls, items: Any, decimals: int
    ) -> List[Dict[str, float]]:
        out: List[Dict[str, float]] = []
        if not isinstance(items, list):
            return out
        scale_dec = cls._price_scale(decimals)
        for entry in items:
            if not isinstance(entry, dict) or "p" not in entry:
                continue
            price = round(float(Decimal(str(entry["p"])) * scale_dec), int(decimals))
            lv = entry.get("l")
            vol = 0.0
            if isinstance(lv, dict):
                vol = float(lv.get("v", 0) or 0)
            elif isinstance(lv, list):
                vol = sum(float(x.get("v", 0) or 0) for x in lv if isinstance(x, dict))
            elif "v" in entry:
                vol = float(entry.get("v", 0) or 0)
            if vol > 0:
                out.append({"price": price, "amount": vol})
        return out

    def _parse_quotes(
        self, ticker: str, slot: str
    ) -> Tuple[List[Dict[str, float]], List[Dict[str, float]], Dict[str, Any]]:
        meta = self._resolve_meta(ticker, slot=slot)
        sec_id = meta["securityId"]
        step = float(meta["step"])
        decimals = int(meta["decimals"])

        raw = self._request("GET", f"/Quotes/{sec_id}/1")
        if isinstance(raw, dict) and isinstance(raw.get("data"), (dict, list)):
            raw = raw["data"]

        asks: List[Dict[str, float]] = []
        bids: List[Dict[str, float]] = []

        if isinstance(raw, dict):
            if "a" in raw or "b" in raw:
                asks = self._parse_compact_side(raw.get("a"), decimals)
                bids = self._parse_compact_side(raw.get("b"), decimals)
            else:
                raw_asks = raw.get("asks") or raw.get("Asks") or []
                raw_bids = raw.get("bids") or raw.get("Bids") or []
                for item in raw_asks:
                    if isinstance(item, dict):
                        p = item.get("price", item.get("Price", 0))
                        v = item.get("volume", item.get("Volume", item.get("amount", 0)))
                        asks.append(
                            {"price": self._steps_to_price(p, step, decimals), "amount": float(v)}
                        )
                for item in raw_bids:
                    if isinstance(item, dict):
                        p = item.get("price", item.get("Price", 0))
                        v = item.get("volume", item.get("Volume", item.get("amount", 0)))
                        bids.append(
                            {"price": self._steps_to_price(p, step, decimals), "amount": float(v)}
                        )

        asks.sort(key=lambda x: x["price"])
        bids.sort(key=lambda x: x["price"], reverse=True)
        return asks, bids, meta

    def _get_foreign_best_prices(
        self,
        slot: str,
        ticker: str,
        asks: List[Dict[str, float]],
        bids: List[Dict[str, float]],
        decimals: int,
    ) -> Tuple[bool, float, float, str]:
        my_buy_vol: Dict[float, float] = {}
        my_sell_vol: Dict[float, float] = {}

        try:
            active_orders = self.get_orders(slot, ticker).get("limitOrders", [])
        except CassandraServerError:
            active_orders = []

        for o in active_orders:
            rem = float(o.get("remainAmount", 0) or 0)
            if rem <= 0:
                continue
            p = round(float(o["price"]), decimals)
            if o.get("side") == "BUY":
                my_buy_vol[p] = my_buy_vol.get(p, 0.0) + rem
            elif o.get("side") == "SELL":
                my_sell_vol[p] = my_sell_vol.get(p, 0.0) + rem

        foreign_bid = 0.0
        for row in bids:
            p = round(float(row["price"]), decimals)
            if float(row["amount"]) - my_buy_vol.get(p, 0.0) > 1e-9:
                foreign_bid = p
                break

        foreign_ask = 0.0
        for row in asks:
            p = round(float(row["price"]), decimals)
            if float(row["amount"]) - my_sell_vol.get(p, 0.0) > 1e-9:
                foreign_ask = p
                break

        if foreign_bid <= 0 or foreign_ask <= 0 or foreign_ask < foreign_bid:
            return (
                False,
                foreign_bid,
                foreign_ask,
                "Не найдены чужие заявки в стакане для автоцены",
            )
        return True, foreign_bid, foreign_ask, ""

    def get_best_prices(self, slot: str, ticker: str) -> Dict[str, Any]:
        asks, bids, meta = self._parse_quotes(ticker, slot)
        decimals = int(meta["decimals"])
        raw_ask = asks[0]["price"] if asks else 0.0
        raw_bid = bids[0]["price"] if bids else 0.0
        ok, f_bid, f_ask, _ = self._get_foreign_best_prices(
            slot, ticker, asks, bids, decimals
        )
        return {
            "bestBid": f_bid if ok else raw_bid,
            "bestAsk": f_ask if ok else raw_ask,
            "rawBestBid": raw_bid,
            "rawBestAsk": raw_ask,
            "lastPrice": 0.0,
            "step": float(meta["step"]),
            "decimals": decimals,
        }

    def get_orderbook(self, slot: str, ticker: str, depth: int = 20) -> Dict[str, Any]:
        asks, bids, _ = self._parse_quotes(ticker, slot)
        asks_d = asks[:depth]
        bids_d = bids[:depth]
        return {
            "bestBid": bids_d[0]["price"] if bids_d else 0.0,
            "bestBidAmount": bids_d[0]["amount"] if bids_d else 0.0,
            "bestAsk": asks_d[0]["price"] if asks_d else 0.0,
            "bestAskAmount": asks_d[0]["amount"] if asks_d else 0.0,
            "bids": bids_d,
            "asks": asks_d,
        }

    def _fetch_candles_range(
        self, sec_id: str, tf_seconds: int, from_ts: int, to_ts: int
    ) -> List[Dict[str, Any]]:
        data = self._request(
            "GET",
            "/Clusters/Candles/periodUnix",
            params={
                "securityId": sec_id,
                "timeFrame": str(tf_seconds),
                "from": int(from_ts),
                "to": int(to_ts),
            },
        )
        rows = data
        if isinstance(data, dict):
            if "history" in data and isinstance(data["history"], (list, str)):
                h = data["history"]
                rows = (json.loads(h) if h.strip() else []) if isinstance(h, str) else h
            else:
                rows = data.get("data", [])
        return rows if isinstance(rows, list) else []

    def get_candles(
        self,
        slot: str,
        ticker: str,
        tf_minutes: int = 5,
        limit: int = 200,
        prepare: bool = True,
    ) -> pd.DataFrame:
        sec_id = self.resolve_security_id(ticker, slot=slot)
        tf_seconds = max(60, int(tf_minutes * 60))
        cache_key = (sec_id, tf_seconds)
        end_ts = int(datetime.now().timestamp())
        now_mono = time.monotonic()

        if not hasattr(self, "_candles_last_fetch"):
            self._candles_last_fetch: Dict[Tuple[str, int], float] = {}
        ttl_sec = getattr(self, "candles_ttl_sec", 5.0)

        cached = self._candles_cache.get(cache_key)
        last_ts = self._candles_last_fetch.get(cache_key, 0.0)

        if cached and len(cached) >= limit and (now_mono - last_ts) < ttl_sec:
            collected = list(cached)
        elif cached and len(cached) >= limit:
            tail_start = end_ts - tf_seconds * 3
            tail = self._fetch_candles_range(sec_id, tf_seconds, tail_start, end_ts)
            merged: Dict[Any, Dict[str, Any]] = {}
            for row in cached + tail:
                if "time" in row:
                    merged[row["time"]] = row
            collected = [merged[k] for k in sorted(merged.keys())]
            self._candles_last_fetch[cache_key] = now_mono
        else:
            chunk_sec = max(tf_seconds * 60, tf_seconds * 240)
            max_lookback_sec = max(chunk_sec * 6, tf_seconds * limit * 4 + 4 * 86400)
            min_ts = end_ts - max_lookback_sec

            collected = []
            cursor_end = end_ts
            while cursor_end > min_ts and len(collected) < limit:
                cursor_start = max(min_ts, cursor_end - chunk_sec)
                try:
                    batch = self._fetch_candles_range(sec_id, tf_seconds, cursor_start, cursor_end)
                except CassandraServerError as err:
                    if "Слишком длинная история" in str(err) and chunk_sec > tf_seconds * 10:
                        chunk_sec = max(tf_seconds * 10, chunk_sec // 2)
                        continue
                    raise
                if batch:
                    collected = batch + collected
                cursor_end = cursor_start

            dedup: Dict[Any, Dict[str, Any]] = {}
            for row in collected:
                if "time" in row:
                    dedup[row["time"]] = row
            collected = [dedup[k] for k in sorted(dedup.keys())]
            self._candles_last_fetch[cache_key] = now_mono

        if len(collected) > limit:
            collected = collected[-limit:]
        self._candles_cache[cache_key] = collected

        df = pd.DataFrame(collected)
        if not df.empty:
            if "time" in df.columns:
                if pd.api.types.is_numeric_dtype(df["time"]):
                    df["time"] = pd.to_datetime(df["time"], unit="s") + pd.Timedelta(hours=3)
                else:
                    df["time"] = (
                        pd.to_datetime(df["time"].astype(str).str.rstrip("Z"), format="ISO8601")
                        + pd.Timedelta(hours=3)
                    )
            df = df.reset_index(drop=True)
            if prepare and "time" in df.columns:
                df.rename(columns={"time": "ms"}, inplace=True)
                if "close" in df.columns and "open" in df.columns:
                    df["direction"] = (df["close"] >= df["open"]).astype(int) * 2 - 1
                if "high" in df.columns and "low" in df.columns:
                    df["middle"] = (df["high"] + df["low"]) / 2.0
                df["x"] = df.index
        return df


    def get_ticks(self, slot: str, ticker: str, limit: int = 500) -> pd.DataFrame:
        sec_id = self.resolve_security_id(ticker, slot=slot)
        with self._ticks_lock:
            rows = list(self._ticks_buffers.get(sec_id, ()))[-limit:]
        if not rows:
            return pd.DataFrame(columns=["time", "price", "amount", "volume"])
        return pd.DataFrame(rows)

    def get_clusters(
        self, slot: str, ticker: str, tf_minutes: int = 5, limit: int = 50
    ) -> pd.DataFrame:
        cols = [
            "time",
            "ms",
            "price",
            "amount",
            "direction",
            "highPrice",
            "lowPrice",
            "maxTickPrice",
            "maxTickAmount",
        ]
        meta = self._resolve_meta(ticker, slot=slot)
        decimals = int(meta["decimals"])
        scale_dec = self._price_scale(decimals)

        data = self._request(
            "GET",
            "/Clusters/History",
            params={
                "securityId": meta["securityId"],
                "durationInMinutes": float(tf_minutes * limit),
                "priceScale": float(meta["step"]),
                "timeScaleInMinutes": float(tf_minutes),
            },
        )
        bars = data.get("data", data) if isinstance(data, dict) else data
        if not isinstance(bars, list) or not bars:
            return pd.DataFrame(columns=cols)

        rows: List[Dict[str, Any]] = []
        for bar in bars[-limit:]:
            if not isinstance(bar, dict):
                continue
            levels = bar.get("levels") or []
            if not levels:
                continue

            raw_time = bar.get("time")
            ts = (
                pd.to_datetime(str(raw_time).rstrip("Z"), format="ISO8601")
                + pd.Timedelta(hours=3)
                if raw_time is not None
                else pd.NaT
            )

            parsed_lvls: List[Tuple[float, float]] = []
            for lvl in levels:
                if not isinstance(lvl, dict) or lvl.get("price") is None:
                    continue
                p_rub = round(float(Decimal(str(lvl["price"])) * scale_dec), decimals)
                vol = float(lvl.get("ask", 0) or 0) + float(lvl.get("bid", 0) or 0)
                parsed_lvls.append((p_rub, vol))

            if not parsed_lvls:
                continue

            prices = [p for p, _ in parsed_lvls]
            poc_price, poc_vol = max(parsed_lvls, key=lambda x: x[1])
            imbalance = float(bar.get("dealsImbalance", 0) or 0)
            direction = "Buy" if imbalance >= 0 else "Sell"
            total_vol = float(
                bar.get("dealsSummary", sum(v for _, v in parsed_lvls)) or 0
            )

            rows.append(
                {
                    "time": ts,
                    "ms": ts,
                    "price": poc_price,
                    "amount": total_vol,
                    "direction": direction,
                    "highPrice": max(prices),
                    "lowPrice": min(prices),
                    "maxTickPrice": poc_price,
                    "maxTickAmount": poc_vol,
                }
            )

        return pd.DataFrame(rows, columns=cols)

    # --- Позиция и торговля (только лимитные ордера) ---

    def get_position(self, slot: str, ticker: str) -> Dict[str, Any]:
        meta = self._resolve_meta(ticker, slot=slot)
        sec_id = meta["securityId"]
        raw = self._request("GET", f"/api/Positions/open/{self.email}") or []
        if isinstance(raw, dict) and isinstance(raw.get("data"), list):
            raw = raw["data"]

        total_amount = 0.0
        avg_price = 0.0
        for pos in raw:
            p_sec = pos.get("secId") or pos.get("securityId") or ""
            if p_sec != sec_id:
                continue
            qty = float(pos.get("currentPos", pos.get("quantity", 0)) or 0)
            side = pos.get("side")
            if side == 1 and qty > 0:
                qty = -qty
            total_amount += qty
            avg_price = float(
                pos.get("averageEntry", pos.get("averagePrice", 0.0)) or 0.0
            )

        return {
            "amount": total_amount,
            "avgPrice": avg_price,
            "isReplicationsDone": True,
        }

    def get_orders(self, slot: str, ticker: str) -> Dict[str, List[Dict[str, Any]]]:
        meta = self._resolve_meta(ticker, slot=slot)
        sec_id = meta["securityId"]
        step = float(meta["step"])
        decimals = int(meta["decimals"])

        active: List[Dict[str, Any]] = []
        seen_ids = set()
        for state in (1, 2):
            try:
                raw = self._request("GET", f"/Order/{self.email}/{state}") or []
            except CassandraServerError:
                continue
            items = raw.get("data", raw) if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                continue
            for o in items:
                o_sec = o.get("securityId") or o.get("secID") or o.get("secId") or ""
                if o_sec != sec_id:
                    continue
                oid = str(
                    o.get("numberUserOrderId")
                    or o.get("numberOrderId")
                    or o.get("exchangeOrderId")
                    or o.get("id")
                    or ""
                )
                if oid and oid in seen_ids:
                    continue
                seen_ids.add(oid)
                side_num = o.get("side", 0)
                side_str = "BUY" if side_num == 0 else "SELL"
                rem_vol = float(
                    o.get("volumeActive", o.get("remainAmount", o.get("volume", 0))) or 0
                )
                src_vol = float(
                    o.get("volumeInitial", o.get("sourceAmount", rem_vol)) or rem_vol
                )
                o_decimals = int(o.get("decimals") if o.get("decimals") is not None else decimals)
                raw_p = float(o.get("priceOrder", o.get("price", 0)) or 0)
                active.append(
                    {
                        "id": oid,
                        "orderId": oid,
                        "side": side_str,
                        "direction": side_str,
                        "amount": src_vol,
                        "sourceAmount": src_vol,
                        "remainAmount": rem_vol,
                        "price": self._steps_to_price(raw_p, step, o_decimals),
                        "state": str(o.get("state", state)),
                    }
                )

        return {"limitOrders": active, "stopOrders": []}

    def _amount_to_lots(self, amount: float, meta: Dict[str, Any]) -> int:
        lot = float(meta["lot"])
        if lot > 0 and amount >= lot:
            return max(1, int(round(amount / lot)))
        return max(1, int(round(amount)))

    @staticmethod
    def _calc_maker_price(
        is_buy: bool,
        foreign_bid: float,
        foreign_ask: float,
        step: float,
        decimals: int,
    ) -> float:
        if is_buy:
            next_tick = round(foreign_bid + step, decimals)
            return next_tick if next_tick < foreign_ask else foreign_bid
        next_tick = round(foreign_ask - step, decimals)
        return next_tick if next_tick > foreign_bid else foreign_ask

    def _send_limit(
        self,
        slot: str,
        ticker: str,
        side_num: int,
        amount: float,
        price: Optional[float],
    ) -> Dict[str, Any]:
        meta = self._resolve_meta(ticker, slot=slot)
        sec_id = meta["securityId"]
        step = float(meta["step"])
        decimals = int(meta["decimals"])

        if price is not None and float(price) > 0:
            final_price = round(round(float(price) / step) * step, decimals)
        else:
            asks, bids, _ = self._parse_quotes(ticker, slot)
            ok, f_bid, f_ask, err = self._get_foreign_best_prices(
                slot, ticker, asks, bids, decimals
            )
            if not ok:
                raise CassandraServerError(err)
            final_price = self._calc_maker_price(
                side_num == 0, f_bid, f_ask, step, decimals
            )

        payload = {
            "email": self.email,
            "tradeAccount": self.trade_account,
            "securityId": sec_id,
            "side": side_num,  # 0 = BUY (лонг), 1 = SELL (шорт)
            "volume": self._amount_to_lots(amount, meta),
            "price": self._price_to_steps(final_price, step, decimals),
        }
        return self._request("POST", "/Order", json=payload)

    def buy_limit(
        self, slot: str, ticker: str, amount: float, price: Optional[float] = None
    ) -> Dict[str, Any]:
        return self._send_limit(slot, ticker, side_num=0, amount=amount, price=price)

    def sell_limit(
        self, slot: str, ticker: str, amount: float, price: Optional[float] = None
    ) -> Dict[str, Any]:
        return self._send_limit(slot, ticker, side_num=1, amount=amount, price=price)

    def cancel(
        self, slot: str, ticker: str, order_id: Optional[str] = None
    ) -> Dict[str, Any]:
        sec_id = self.resolve_security_id(ticker, slot=slot)
        if order_id is None:
            return self._request("DELETE", f"/api/orders/cancelMassBySecurityId/{sec_id}")
        if str(order_id).isdigit():
            return self._request(
                "DELETE", f"/api/orders/cancel/{self.email}/{int(order_id)}"
            )
        return self._request(
            "DELETE", f"/api/orders/cancelByExchangeOrderId/{order_id}"
        )

    def sync_orders(
        self,
        slot: str,
        ticker: str,
        orders: List[Dict[str, Any]],
        freeze_partial: bool = True,
    ) -> Dict[str, Any]:
        meta = self._resolve_meta(ticker, slot=slot)
        step = float(meta["step"])
        decimals = int(meta["decimals"])
        eps = step * 0.1

        incoming = [o for o in (orders or []) if float(o.get("amount", 0)) > 0]
        foreign_bid = 0.0
        foreign_ask = 0.0

        needs_auto_price = any(
            o.get("price") is None or float(o.get("price", 0)) <= 0 for o in incoming
        )
        if needs_auto_price:
            asks, bids, _ = self._parse_quotes(ticker, slot)
            ok, f_bid, f_ask, err = self._get_foreign_best_prices(
                slot, ticker, asks, bids, decimals
            )
            if not ok:
                raise CassandraServerError(err)
            foreign_bid = f_bid
            foreign_ask = f_ask

        desired_list: List[Dict[str, Any]] = []
        for item in incoming:
            side = str(item["side"]).upper()
            if side not in ("BUY", "SELL"):
                raise CassandraServerError(f"Некорректная сторона заявки: {item['side']}")
            is_buy = side == "BUY"
            raw_price = item.get("price")
            if raw_price is not None and float(raw_price) > 0:
                final_price = round(round(float(raw_price) / step) * step, decimals)
            else:
                final_price = self._calc_maker_price(
                    is_buy, foreign_bid, foreign_ask, step, decimals
                )
            amt = float(item["amount"])
            desired_list.append(
                {
                    "side": side,
                    "amount": amt,
                    "lots": self._amount_to_lots(amt, meta),
                    "price": final_price,
                }
            )

        active_orders = [
            o
            for o in self.get_orders(slot, ticker).get("limitOrders", [])
            if float(o.get("remainAmount", 0)) > 0
        ]
        unmatched = list(desired_list)
        canceled_count = 0

        for existing in active_orders:
            ex_rem = int(round(float(existing["remainAmount"])))
            ex_src = int(round(float(existing.get("sourceAmount", ex_rem))))
            is_partially_filled = ex_rem < ex_src

            match_idx = next(
                (
                    i
                    for i, d in enumerate(unmatched)
                    if d["side"] == existing["side"]
                    and d["lots"] == ex_rem
                    and abs(d["price"] - float(existing["price"])) < eps
                ),
                -1,
            )

            if match_idx < 0 and freeze_partial and is_partially_filled:
                match_idx = next(
                    (
                        i
                        for i, d in enumerate(unmatched)
                        if d["side"] == existing["side"] and d["lots"] == ex_rem
                    ),
                    -1,
                )

            if match_idx >= 0:
                unmatched.pop(match_idx)
            else:
                self.cancel(slot, ticker, order_id=existing["orderId"])
                canceled_count += 1

        placed_count = 0
        for d in unmatched:
            if d["side"] == "BUY":
                self.buy_limit(slot, ticker, d["amount"], d["price"])
            else:
                self.sell_limit(slot, ticker, d["amount"], d["price"])
            placed_count += 1

        return {
            "success": True,
            "foreignBestBid": foreign_bid,
            "foreignBestAsk": foreign_ask,
            "kept": len(desired_list) - len(unmatched),
            "canceled": canceled_count,
            "placed": placed_count,
        }

    def get_glass_df(
        self,
        slot: str,
        ticker: str,
        depth: int = 20,
        step: Optional[float] = None,
        decimals: int = 2,
    ) -> pd.DataFrame:
        ob = self.get_orderbook(slot, ticker, depth=depth)
        orders_data = self.get_orders(slot, ticker)
        limit_orders = orders_data.get("limitOrders", [])

        my_order_prices = {
            round(float(o["price"]), decimals)
            for o in limit_orders
            if o.get("remainAmount", 0) > 0
        }

        asks = ob.get("asks", [])
        bids = ob.get("bids", [])

        if not asks and not bids:
            return pd.DataFrame(
                columns=["price", "amount", "type_cell", "vol_per", "have_order"]
            )

        rows = []
        for i, item in enumerate(reversed(asks)):
            p = round(float(item["price"]), decimals)
            is_best = i == len(asks) - 1
            rows.append(
                {
                    "price": p,
                    "amount": float(item["amount"]),
                    "type_cell": "bask" if is_best else "ask",
                    "have_order": p in my_order_prices,
                }
            )

        best_ask = round(float(ob.get("bestAsk", 0)), decimals)
        best_bid = round(float(ob.get("bestBid", 0)), decimals)
        if step and step > 0 and best_ask > best_bid:
            spred_ticks = int(round((best_ask - best_bid) / step)) - 1
            for s_idx in range(1, min(spred_ticks + 1, 50)):
                p = round(best_ask - s_idx * step, decimals)
                rows.append(
                    {
                        "price": p,
                        "amount": 0.0,
                        "type_cell": "spred",
                        "have_order": p in my_order_prices,
                    }
                )

        for i, item in enumerate(bids):
            p = round(float(item["price"]), decimals)
            is_best = i == 0
            rows.append(
                {
                    "price": p,
                    "amount": float(item["amount"]),
                    "type_cell": "bbid" if is_best else "bid",
                    "have_order": p in my_order_prices,
                }
            )

        df = pd.DataFrame(rows)
        max_vol = df["amount"].max() if not df.empty else 0
        df["vol_per"] = (
            ((df["amount"] / max_vol) * 100).round().astype(int) if max_vol > 0 else 0
        )
        return df
