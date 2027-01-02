import os
import time
import traceback
import pandas as pd
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

from strategies.BaseTE import BaseTE
from traders.cassandra.CassandraClient import CassandraClient
from traders.cscalp_sdk_trader.CscalpClient import CscalpClient
from traders.online_sim_trader.db_storage import SimDBStorage, normalize_market_prefix
from traders.online_sim_trader.order_queue_engine import VirtualOrderBookAccount


class OnlineSimTrader:
    """
    Онлайн-симулятор торговли в реальном времени поверх CScalp SDK Server или Cassandra API.
    - Поддерживает множество независимых стратегий на один тикер.
    - Поддерживает парные стратегии как отдельные портфельные сущности.
    - Исполняет ТОЛЬКО лимитные заявки с честной очередью по ленте тиков.
    - Хранит активные ордера в RAM, а открытые и закрытые позиции — в SQLite.
    """

    def __init__(
        self,
        group_cfg: Dict[str, Dict[str, Tuple[int, int]]],
        single_bots_cfg: Dict[str, Dict[str, List[Tuple[Any, tuple, Any]]]],
        pair_bots_cfg: Optional[Dict[str, List[Tuple[str, Dict[str, int], int, Tuple[Any, tuple, Any]]]]] = None,
        db_path: str = 'dbs/sim_cs.db',
        fee_rate: float = 0.0002,
        base_url: str = 'http://localhost:7777',
        candles_limit: int = 201,
        close_on_time: bool = True,
        close_map: tuple = ((21, 30), (21, 30), (21, 30), (21, 30), (21, 30), (17, 30), (17, 30)),
        verbose_orders: bool = False,
        data_source: str = 'cscalp',
        client: Any = None,
        is_futures: bool | None = None
    ):
        self.data_source = (data_source or 'cscalp').strip().lower()
        if client is not None:
            self.client = client
        elif self.data_source == 'cassandra':
            self.client = CassandraClient()
        elif self.data_source == 'cscalp':
            self.client = CscalpClient(base_url=base_url)
        else:
            raise ValueError(
                f"Неизвестный data_source='{data_source}'. Допустимые значения: 'cscalp', 'cassandra'."
            )

        self.db = SimDBStorage(db_path=db_path, fee_rate=fee_rate)
        self.candles_limit = candles_limit
        self.close_on_time = close_on_time
        self.close_time = close_map[datetime.now().weekday()]
        self.force_mode: Optional[int] = None
        self.is_futures = ('FUT' in str(db_path).upper()) if is_futures is None else bool(is_futures)


        self.verbose_orders = verbose_orders

        self.folder_error = '_logs/error_logs_OnlineSimTrader'
        os.makedirs(self.folder_error, exist_ok=True)

        # Метаданные инструментов: (slot, ticker) -> {'lot', 'tf', 'step', 'decimals', 'ticker_id', 'last_tick_key'}
        self.instruments: Dict[Tuple[str, str], Dict[str, Any]] = {}
        slots_to_subscribe: Dict[str, List[str]] = {}

        for slot, tickers_dict in group_cfg.items():
            for ticker, (lot, tf) in tickers_dict.items():
                slots_to_subscribe.setdefault(slot, []).append(ticker)
                self.instruments[(slot, ticker)] = {
                    'lot': int(lot),
                    'tf': int(tf),
                    'step': 0.01,
                    'decimals': 2,
                    'ticker_id': self.db.get_or_create_ticker(ticker),
                    'last_tick_key': None,
                }

        self._init_connections(slots_to_subscribe)

        # Список всех виртуальных роботов (одиночных и парных)
        self.sim_bots: List[Dict[str, Any]] = []
        self._build_single_bots(single_bots_cfg)
        self._build_pair_bots(pair_bots_cfg or {})
        

    def _init_connections(self, slots_to_subscribe: Dict[str, List[str]]):
        if not slots_to_subscribe:
            return
        slots = list(slots_to_subscribe.keys())
        cli_name = type(self.client).__name__
        print(f"[OnlineSimTrader] Ожидание слотов ({cli_name}): {slots}...")
        self.client.wait_until_ready(slots, timeout_sec=30.0)

        for slot, tickers in slots_to_subscribe.items():
            self.client.subscribe(slot, tickers)
            print(f"[OnlineSimTrader] Подписка оформлена ({cli_name}): {slot} -> {tickers}")

        for (slot, ticker), inst in self.instruments.items():
            deadline = time.time() + 15.0
            while True:
                try:
                    bp = self.client.get_best_prices(slot, ticker)
                    if 'step' in bp and 'decimals' in bp and bp['step'] > 0:
                        inst['step'] = bp['step']
                        inst['decimals'] = bp['decimals']
                        break
                except Exception:
                    pass
                if time.time() > deadline:
                    raise TimeoutError(f"Не удалось получить шаг цены для {slot}:{ticker}")
                time.sleep(0.2)

    @staticmethod
    def _format_bot_name(tf: int, te_cls: Any, params: tuple, suffix: str = '') -> str:
        params_str = '_'.join(str(p) for p in params)
        base = f"{tf}_{te_cls.__name__}_{params_str}" if params_str else f"{tf}_{te_cls.__name__}"
        return f"{base}_{suffix}" if suffix else base

    def _build_single_bots(self, single_cfg: Dict[str, Dict[str, List[Tuple[Any, tuple, Any]]]]):
        seen_keys = set()
        for slot, tickers_map in single_cfg.items():
            for ticker, strategies_list in tickers_map.items():
                inst = self.instruments.get((slot, ticker))
                if not inst:
                    print(f"[WARN] Тикер {slot}:{ticker} отсутствует в group_cfg, пропускаем.")
                    continue

                safe_slot = normalize_market_prefix(slot)
                for te_cls, params, mode in strategies_list:
                    if te_cls is BaseTE:
                        continue

                    unique_key = (slot, ticker, te_cls, params, mode)
                    if unique_key in seen_keys:
                        print(f"[WARN] Пропущен дубль стратегии: {slot}:{ticker} -> {te_cls.__name__}{params}")
                        continue
                    seen_keys.add(unique_key)

                    bot_name = f"{safe_slot}_{self._format_bot_name(inst['tf'], te_cls, params)}"
                    robot_id = self.db.get_or_create_robot(bot_name, inst['tf'])
                    te_instance = te_cls(ticker, inst['step'], mode, *params)

                    self.sim_bots.append({
                        'is_pair': False,
                        'slot': slot,
                        'main_ticker': ticker,
                        'tf': inst['tf'],
                        'name': bot_name,
                        'robot_id': robot_id,
                        'te': te_instance,
                        'lots': {ticker: inst['lot']},
                        'books': {ticker: VirtualOrderBookAccount(inst['step'], inst['decimals'], bot_name=bot_name, verbose=self.verbose_orders)},
                    })
        print(f"[OnlineSimTrader] Инициализировано одиночных ботов: {sum(1 for b in self.sim_bots if not b['is_pair'])}")

    def _build_pair_bots(self, pair_cfg: Dict[str, List[Tuple[str, Dict[str, int], int, Tuple[Any, tuple, Any]]]]):
        for slot, pair_list in pair_cfg.items():
            for pair_key, qty_map, tf, (te_cls, params, mode) in pair_list:
                tickers = list(qty_map.keys())
                main_ticker = tickers[0]
                main_inst = self.instruments.get((slot, main_ticker))
                if not main_inst:
                    print(f"[WARN] Основной тикер пары {slot}:{main_ticker} не найден в group_cfg.")
                    continue

                safe_slot = normalize_market_prefix(slot)
                bot_name = f"{safe_slot}_{self._format_bot_name(tf, te_cls, params, suffix=pair_key)}"
                books = {}
                for t in tickers:
                    t_inst = self.instruments.get((slot, t))
                    if not t_inst:
                        raise ValueError(f"Второй тикер пары {slot}:{t} не подписан в group_cfg!")
                    books[t] = VirtualOrderBookAccount(t_inst['step'], t_inst['decimals'], bot_name=bot_name, verbose=self.verbose_orders)

                robot_id = self.db.get_or_create_robot(bot_name, tf)
                te_instance = te_cls(main_ticker, main_inst['step'], mode, *params)

                self.sim_bots.append({
                    'is_pair': True,
                    'slot': slot,
                    'main_ticker': main_ticker,
                    'tf': int(tf),
                    'name': bot_name,
                    'robot_id': robot_id,
                    'te': te_instance,
                    'lots': {t: int(q) for t, q in qty_map.items()},
                    'books': books,
                })
        print(f"[OnlineSimTrader] Инициализировано парных ботов: {sum(1 for b in self.sim_bots if b['is_pair'])}")

    # ================= ВРЕМЯ И ОБРАБОТКА ТИКОВ =================

    def _check_time(self) -> int:
        if self.force_mode is not None:
            return self.force_mode

        now = datetime.now()
        chour, cminute = now.hour, now.minute

        # Дневной клиринг срочного рынка MOEX (14:00 - 14:05): снимаем заявки и ставим на паузу
        if self.is_futures and chour == 14 and 0 <= cminute < 5:
            return 0

        # Вечерний клиринг / аукцион MOEX (18:55 - 19:00): полностью ставим симуляцию на паузу
        if chour == 18 and cminute >= 55:
            return 0

        if chour >= 7:
            if chour >= self.close_time[0] - 1:
                if cminute > self.close_time[1]:
                    return -1 if chour >= self.close_time[0] else -2
                elif chour == self.close_time[0]:
                    return -2
                elif chour > self.close_time[0]:
                    return -1
            return 1
        return 0


    def _extract_new_ticks(self, slot: str, ticker: str, full_ticks_df: pd.DataFrame) -> pd.DataFrame:
        """Отфильтровывает только новые сделки с прошлого опроса (чтобы не исполнять очередь дважды)."""
        if full_ticks_df is None or full_ticks_df.empty:
            return pd.DataFrame()

        inst = self.instruments[(slot, ticker)]
        id_col = 'id' if 'id' in full_ticks_df.columns else 'time'
        last_key = inst['last_tick_key']

        if last_key is None:
            # На самом первом запуске фиксируем хвост ленты, не исполняя старые сделки до старта бота
            inst['last_tick_key'] = full_ticks_df[id_col].iloc[-1]
            return pd.DataFrame()

        new_df = full_ticks_df[full_ticks_df[id_col] > last_key]
        if not new_df.empty:
            inst['last_tick_key'] = new_df[id_col].iloc[-1]
        return new_df

    # ================= РАСЧЁТ ЗАЯВОК (ТОЛЬКО ЛИМИТНЫЕ) =================

    def _build_desired_orders(
        self,
        book: VirtualOrderBookAccount,
        lot: int,
        action: Any,
        current_amount: int,
        bp: Dict[str, Any],
        levels: List[float],
    ) -> List[Dict[str, Any]]:
        if action is None:
            # Если стратегия вернула None — оставляем уже стоящие лимитные заявки без изменений
            return [
                {'side': o.side, 'amount': o.remain_amount, 'price': o.price}
                for o in book.active_orders
            ]

        bbid = bp.get('bestBid', 0.0)
        bask = bp.get('bestAsk', 0.0)
        if bbid <= 0 or bask <= 0 or bask < bbid:
            return []

        if isinstance(action, (int, float)):
            target_amount = int(round(action * lot))
            diff = target_amount - current_amount
            if diff > 0:
                return [{'side': 'BUY', 'amount': abs(diff), 'price': None}]
            elif diff < 0:
                return [{'side': 'SELL', 'amount': abs(diff), 'price': None}]
            return []

        if isinstance(action, str):
            if 'step' in action:
                parts = action.split('_')
                type_act, dir_act, mult = parts[0], parts[1], int(parts[3])
                buy_p = round(bbid - mult * book.step, book.decimals) if mult > 0 else None
                sell_p = round(bask + mult * book.step, book.decimals) if mult > 0 else None
                orders = []
                if type_act == 'spred':
                    if dir_act in ('long', 'all') and current_amount < lot:
                        orders.append({'side': 'BUY', 'amount': lot - current_amount, 'price': buy_p})
                    if dir_act in ('short', 'all') and current_amount > -lot:
                        orders.append({'side': 'SELL', 'amount': lot + current_amount, 'price': sell_p})
                    if dir_act == 'long' and current_amount > 0:
                        orders.append({'side': 'SELL', 'amount': current_amount, 'price': sell_p})
                    if dir_act == 'short' and current_amount < 0:
                        orders.append({'side': 'BUY', 'amount': abs(current_amount), 'price': buy_p})
                elif type_act == 'open':
                    if dir_act in ('long', 'all') and current_amount < lot:
                        orders.append({'side': 'BUY', 'amount': lot - current_amount, 'price': buy_p})
                    if dir_act in ('short', 'all') and current_amount > -lot:
                        orders.append({'side': 'SELL', 'amount': lot + current_amount, 'price': sell_p})
                else:
                    if dir_act in ('long', 'all') and current_amount > 0:
                        orders.append({'side': 'SELL', 'amount': abs(current_amount), 'price': sell_p})
                    if dir_act in ('short', 'all') and current_amount < 0:
                        orders.append({'side': 'BUY', 'amount': abs(current_amount), 'price': buy_p})
                return orders

            if action == 'ladder_level' and isinstance(levels, dict) and 'ladder_orders' in levels:
                return [
                    {
                        'side': side,
                        'amount': int(amt) * lot,
                        'price': round(round(float(price) / book.step) * book.step, book.decimals),
                    }
                    for side, amt, price in levels['ladder_orders']
                    if int(amt) > 0 and price is not None and float(price) > 0
                ]

            if 'level' in action:
                if not levels:
                    return []

                cur_amt = current_amount
                parts = action.split('_')
                type_act, dir_act = parts[0], parts[1]
                buy_p = None
                sell_p = None

                if isinstance(levels, dict):
                    raw_b = levels.get('buy_level')
                    raw_s = levels.get('sell_level')
                    if raw_b is not None and float(raw_b) > 0:
                        cand_b = round(round(float(raw_b) / book.step) * book.step, book.decimals)
                        if cand_b < bask:
                            buy_p = cand_b
                    if raw_s is not None and float(raw_s) > 0:
                        cand_s = round(round(float(raw_s) / book.step) * book.step, book.decimals)
                        if cand_s > bbid:
                            sell_p = cand_s
                else:
                    clean_lvls = [
                        round(round(float(l) / book.step) * book.step, book.decimals)
                        for l in levels
                        if l is not None and float(l) > 0
                    ]
                    buy_c = [l for l in clean_lvls if l < bask]
                    sell_c = [l for l in clean_lvls if l > bbid]
                    buy_p = max(buy_c) if buy_c else None
                    sell_p = min(sell_c) if sell_c else None

                orders = []
                if type_act == 'spred':
                    if dir_act == 'long':
                        if cur_amt < lot and buy_p is not None:
                            orders.append({'side': 'BUY', 'amount': lot - cur_amt, 'price': buy_p})
                        if cur_amt > 0 and sell_p is not None:
                            orders.append({'side': 'SELL', 'amount': cur_amt, 'price': sell_p})
                    elif dir_act == 'short':
                        if cur_amt > -lot and sell_p is not None:
                            orders.append({'side': 'SELL', 'amount': lot + cur_amt, 'price': sell_p})
                        if cur_amt < 0 and buy_p is not None:
                            orders.append({'side': 'BUY', 'amount': abs(cur_amt), 'price': buy_p})
                    else:  # 'all'
                        if cur_amt < lot and buy_p is not None:
                            orders.append({'side': 'BUY', 'amount': lot - cur_amt, 'price': buy_p})
                        if cur_amt > -lot and sell_p is not None:
                            orders.append({'side': 'SELL', 'amount': lot + cur_amt, 'price': sell_p})
                elif type_act == 'open':
                    if dir_act in ('long', 'all') and cur_amt < lot and buy_p is not None:
                        orders.append({'side': 'BUY', 'amount': lot - cur_amt, 'price': buy_p})
                    if dir_act in ('short', 'all') and cur_amt > -lot and sell_p is not None:
                        orders.append({'side': 'SELL', 'amount': lot + cur_amt, 'price': sell_p})
                else:  # 'close'
                    if dir_act in ('long', 'all') and cur_amt > 0 and sell_p is not None:
                        orders.append({'side': 'SELL', 'amount': abs(cur_amt), 'price': sell_p})
                    if dir_act in ('short', 'all') and cur_amt < 0 and buy_p is not None:
                        orders.append({'side': 'BUY', 'amount': abs(cur_amt), 'price': buy_p})
                return orders

            if action in ('close_long', 'stop_close_long') and current_amount > 0:
                return [{'side': 'SELL', 'amount': abs(current_amount), 'price': None}]
            if action in ('close_short', 'stop_close_short') and current_amount < 0:
                return [{'side': 'BUY', 'amount': abs(current_amount), 'price': None}]
            if action == 'close_all' and current_amount != 0:
                side = 'SELL' if current_amount > 0 else 'BUY'
                return [{'side': side, 'amount': abs(current_amount), 'price': None}]
            if action == 'open_long' and current_amount != lot:
                diff = lot - current_amount
                return [{'side': 'BUY' if diff > 0 else 'SELL', 'amount': abs(diff), 'price': None}]
            if action == 'open_short' and current_amount != -lot:
                diff = -lot - current_amount
                return [{'side': 'BUY' if diff > 0 else 'SELL', 'amount': abs(diff), 'price': None}]

        return []

    def _apply_close_on_time(self, action: Any, time_mode: int, pos_units: int = 0) -> Any:
        if self.force_mode is None and not self.close_on_time:
            return action
        if isinstance(action, dict):
            return {k: self._apply_close_on_time(v, time_mode, pos_units) for k, v in action.items()}
        if time_mode == -1:
            return 'close_all'
        if time_mode == -2:
            if isinstance(action, str):
                return (
                    action.replace('open_long', 'close_short')
                    .replace('open_short', 'close_long')
                    .replace('spred', 'close')
                )
            elif isinstance(action, (int, float)):
                if pos_units == 0 or (pos_units > 0 and action < 0) or (pos_units < 0 and action > 0):
                    return 0
        return action

    # ================= КЭШИРУЮЩИЕ ХЕЛПЕРЫ НА ОДИН ЦИКЛ ОПРОСА =================

    def _get_cached_bp(self, slot: str, ticker: str) -> Dict[str, Any]:
        key = (slot, ticker)
        if key not in self._cache_bp:
            self._cache_bp[key] = self.client.get_best_prices(slot, ticker)
        return self._cache_bp[key]

    def _get_cached_glass(self, slot: str, ticker: str) -> pd.DataFrame:
        key = (slot, ticker)
        if key not in self._cache_glass:
            inst = self.instruments[key]
            self._cache_glass[key] = self.client.get_glass_df(
                slot, ticker, depth=20, step=inst['step'], decimals=inst['decimals']
            )
        return self._cache_glass[key]

    def _get_cached_ticks(self, slot: str, ticker: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
        key = (slot, ticker)
        if key not in self._cache_full_ticks:
            full_t = self.client.get_ticks(slot, ticker, limit=500)
            self._cache_full_ticks[key] = full_t
            self._cache_new_ticks[key] = self._extract_new_ticks(slot, ticker, full_t)
        return self._cache_full_ticks[key], self._cache_new_ticks[key]

    def _get_cached_candles(self, slot: str, ticker: str, tf_minutes: int) -> pd.DataFrame:
        key = (slot, ticker, tf_minutes)
        if key not in self._cache_candles:
            self._cache_candles[key] = self.client.get_candles(
                slot, ticker, tf_minutes=tf_minutes, limit=self.candles_limit
            )
        return self._cache_candles[key]

    def _get_cached_clusters(self, slot: str, ticker: str, tf_minutes: int) -> pd.DataFrame:
        key = (slot, ticker, tf_minutes)
        if key not in self._cache_clusters:
            self._cache_clusters[key] = self.client.get_clusters(
                slot, ticker, tf_minutes=tf_minutes, limit=50
            )
        return self._cache_clusters[key]

    # ================= ОСНОВНОЙ ЦИКЛ ОПРОСА =================

    def run_once(self):
        time_mode = self._check_time()
        if time_mode == 0:
            for bot in self.sim_bots:
                for book in bot['books'].values():
                    if book.active_orders:
                        book.active_orders.clear()
            return


        # Сбрасываем кэш рыночных данных на текущий цикл опроса
        self._cache_bp: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._cache_candles: Dict[Tuple[str, str, int], pd.DataFrame] = {}
        self._cache_glass: Dict[Tuple[str, str], pd.DataFrame] = {}
        self._cache_new_ticks: Dict[Tuple[str, str], pd.DataFrame] = {}
        self._cache_full_ticks: Dict[Tuple[str, str], pd.DataFrame] = {}
        self._cache_clusters: Dict[Tuple[str, str, int], pd.DataFrame] = {}

        for bot in self.sim_bots:
            try:
                slot = bot['slot']
                main_ticker = bot['main_ticker']
                te: BaseTE = bot['te']
                needs = te.needs_info or {}

                # 1. Проверяем исполнение активных виртуальных заявок по стакану и новой ленте тиков
                for t_sym, book in bot['books'].items():
                    t_bp = self._get_cached_bp(slot, t_sym)
                    _, new_ticks = self._get_cached_ticks(slot, t_sym)
                    fills = book.match_with_orderbook(t_bp) + book.match_with_ticks(new_ticks)
                    if fills:
                        t_id = self.instruments[(slot, t_sym)]['ticker_id']
                        for order_id, side, fill_qty, fill_price in fills:
                            new_pos = self.db.apply_fill(bot['robot_id'], t_id, side, fill_qty, fill_price)
                            now_s = datetime.now().strftime('%H:%M:%S.%f')[:-3]
                            msg = (
                                f"[{now_s}] FILL [{order_id}] | {bot['name']} | {t_sym} | "
                                f"{side} {fill_qty} @ {fill_price} -> pos={new_pos}"
                            )
                            print(msg, flush=True)
                            with open('_logs/sim_trades.log', 'a', encoding='utf-8') as lf:
                                lf.write(msg + '\n')

                # 2. Собираем tdata для стратегии
                bp = self._get_cached_bp(slot, main_ticker)
                main_t_id = self.instruments[(slot, main_ticker)]['ticker_id']
                pos_info = self.db.get_open_position(bot['robot_id'], main_t_id)
                cur_amount = pos_info['amount']
                avg_price = pos_info['avgPrice']
                lot = bot['lots'][main_ticker]
                step = self.instruments[(slot, main_ticker)]['step']

                pos_units = int(round(cur_amount / lot)) if (cur_amount != 0 and lot > 0) else 0
                if cur_amount != 0 and pos_units == 0:
                    pos_units = 1 if cur_amount > 0 else -1

                delta = None
                if cur_amount != 0 and avg_price > 0 and step > 0:
                    if cur_amount > 0 and bp.get('bestAsk', 0) > 0:
                        delta = (bp['bestAsk'] - avg_price) / step
                    elif cur_amount < 0 and bp.get('bestBid', 0) > 0:
                        delta = (avg_price - bp['bestBid']) / step

                tdata: Dict[str, Any] = {}
                if 'chart' in needs:
                    tdata['chart'] = self._get_cached_candles(slot, main_ticker, bot['tf']).copy()
                if 'charts' in needs:
                    tdata['charts'] = {}
                    for item in needs['charts']:
                        req_t = item[0] if isinstance(item, tuple) else item
                        req_tf = item[1] if (isinstance(item, tuple) and len(item) > 1) else bot['tf']
                        tdata['charts'].setdefault(req_t, []).append(
                            self._get_cached_candles(slot, req_t, req_tf).copy()
                        )
                if 'full_glass' in needs or 'orderbook' in needs:
                    tdata['fg'] = self._get_cached_glass(slot, main_ticker)
                if 'tapes' in needs:
                    tdata['tapes'] = {s: self._get_cached_ticks(slot, s)[0] for s in needs['tapes']}
                if 'spred' in needs:
                    tdata['spred'] = round((bp['bestAsk'] - bp['bestBid']) / step) if step else 0
                if 'poss' in needs:
                    tdata['poss'] = {
                        s: self.db.get_open_position(bot['robot_id'], self.instruments[(slot, s)]['ticker_id'])
                        for s in needs['poss']
                    }
                if 'orders' in needs:
                    tdata['orders'] = bot['books'][main_ticker].get_orders_payload()
                if 'clusters' in needs:
                    cl_req = needs['clusters']
                    if isinstance(cl_req, tuple):
                        cl_ticker = cl_req[0]
                        cl_tf = int(cl_req[1]) if len(cl_req) > 1 else bot['tf']
                    else:
                        cl_ticker = cl_req
                        cl_tf = bot['tf']
                    tdata['clusters'] = self._get_cached_clusters(slot, cl_ticker, cl_tf)

                # 3. Получаем решение стратегии и синхронизируем виртуальные лимитки
                pdata = te.preprocessing(tdata)
                raw_action = te(pdata, pos_units, delta)
                action = self._apply_close_on_time(raw_action, time_mode, pos_units)
                levels = pdata.get('levels') if isinstance(pdata, dict) else None

                if isinstance(action, dict):
                    for target_sym, sub_action in action.items():
                        sub_book = bot['books'].get(target_sym)
                        if not sub_book:
                            continue
                        sub_t_id = self.instruments[(slot, target_sym)]['ticker_id']
                        sub_pos = self.db.get_open_position(bot['robot_id'], sub_t_id)['amount']
                        sub_bp = self._get_cached_bp(slot, target_sym)
                        sub_glass = self._get_cached_glass(slot, target_sym)
                        desired = self._build_desired_orders(
                            sub_book, bot['lots'][target_sym], sub_action, sub_pos, sub_bp, levels or []
                        )
                        sub_book.sync_orders(desired, sub_bp, sub_glass)
                else:
                    main_book = bot['books'][main_ticker]
                    main_glass = self._get_cached_glass(slot, main_ticker)
                    desired = self._build_desired_orders(
                        main_book, lot, action, cur_amount, bp, levels or []
                    )
                    main_book.sync_orders(desired, bp, main_glass)

            except Exception as err:
                log_path = os.path.join(self.folder_error, f"OnlineSim_{bot['name']}.txt")
                print(f"[OnlineSimTrader ERROR] {bot['name']} -> {type(err).__name__}: {err}")
                with open(log_path, 'a', encoding='utf-8') as f:
                    f.write(f"{datetime.now()}\n{traceback.format_exc()}\n{'=' * 40}\n")

    def run_forever(self, poll_interval: float = 0.5):
        print(f"[OnlineSimTrader] Старт онлайн-симуляции (интервал={poll_interval}с)...")
        try:
            while True:
                self.run_once()
                time.sleep(poll_interval)
        except KeyboardInterrupt:
            print("[OnlineSimTrader] Остановка по команде пользователя.")
        finally:
            if hasattr(self.client, 'close'):
                self.client.close()
            self.db.close()
