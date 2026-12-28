import os
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from strategies.BaseTE import BaseTE


class LTE6a_KHAZADDUM(BaseTE):
    """
    Лимитный сборщик спреда с опорой на ближайшую плотность в стакане
    (эволюция LTE5a_MORIA).
    Правки по итогам разбора живых логов (LSNGP, OGKB) и запуска в CSTrader:
      1) Исправлена постановка относительно плотности: покупка встаёт НА ШАГ ВЫШЕ
         плотности в бидах (bid_dens + step), продажа — НА ШАГ НИЖЕ плотности в асках
         (ask_dens - step), а не позади неё.
      2) Ограничен максимальный отступ лимитки от эффективного края стакана
         (max_offset_steps = 4), чтобы заявки не улетали на 15-35 шагов вверх.
      3) Фильтр пыли на краю стакана (min_edge_lots) и гистерезис выхода по сжатию
         спреда (exit_hysteresis_steps).
      4) Исправлен разбор направления сделок в ленте: числовые 0 / 0.0 -> BUY и
         1 / 1.0 -> SELL, текстовые токены разбираются по смыслу.
      5) Снимок стакана хранится в self._last_fg и НЕ кладётся в возвращаемый словарь
         pdata, чтобы JSON-сериализация состояния в CSTrader не падала с TypeError.
      6) Сигнатура из 16 аргументов после (symbol, price_step, mode) сохранена 1-в-1:
         (..., exit_spred_steps, exit_hysteresis_steps, min_edge_lots, debug_glass),
         плюс опциональный max_offset_steps = 4 в самом конце.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        min_spred_steps: int = 4,
        min_spred_pct: float = 0.12,
        max_bar_pct: float = 0.60,
        max_depth_steps: int = 10,
        tape_len: int = 40,
        min_side_ratio: float = 0.25,
        density_mult: float = 4.0,
        min_density_lots: float = 15.0,
        bar_window: int = 12,
        exit_spred_steps: int = 2,
        exit_hysteresis_steps: int = 1,
        min_edge_lots: float = 10.0,
        debug_glass: int = 0,
        max_offset_steps: int = 4,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.min_spred_steps = int(min_spred_steps)
        self.min_spred_pct = float(min_spred_pct)
        self.max_bar_pct = float(max_bar_pct)
        self.max_depth_steps = int(max_depth_steps)
        self.tape_len = int(tape_len)
        self.min_side_ratio = float(min_side_ratio)
        self.density_mult = float(density_mult)
        self.min_density_lots = float(min_density_lots)
        self.bar_window = int(bar_window)
        self.exit_spred_steps = int(exit_spred_steps)
        self.exit_hysteresis_steps = max(0, int(exit_hysteresis_steps))
        self.min_edge_lots = float(min_edge_lots)
        self.debug_glass = int(debug_glass)
        self.max_offset_steps = max(0, int(max_offset_steps))

        self._last_fg: Optional[pd.DataFrame] = None
        self._entry_long_support: Optional[float] = None
        self._entry_short_support: Optional[float] = None
        self._in_tight_spread_exit: bool = False
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _parse_sides(self, tape_df: pd.DataFrame) -> np.ndarray:
        col = None
        for candidate in ('side', 'direction', 'dir', 'type'):
            if candidate in tape_df.columns:
                col = candidate
                break
        if col is None:
            return np.full(len(tape_df), 'BUY', dtype=object)

        out: List[str] = []
        for raw in tape_df[col].tolist():
            s = str(raw).strip().upper()
            if s in ('0', '0.0', 'BUY', 'B', 'LONG', 'BID'):
                out.append('BUY')
            else:
                out.append('SELL')
        return np.asarray(out, dtype=object)

    def _analyze_tape(self, tape_df: Optional[pd.DataFrame]) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty:
            return {'ok': False, 'avg_vol': 0.0, 'buy_ratio': 0.5}

        df = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in df.columns else 'volume'
        vols = pd.to_numeric(df[vol_col], errors='coerce').fillna(0.0).to_numpy(dtype=float)
        mask = vols > 0
        if int(np.sum(mask)) < 10:
            return {'ok': False, 'avg_vol': 0.0, 'buy_ratio': 0.5}

        df = df.iloc[mask]
        vols = vols[mask]
        total_vol = float(np.sum(vols))
        if total_vol <= 0:
            return {'ok': False, 'avg_vol': 0.0, 'buy_ratio': 0.5}

        sides = self._parse_sides(df)
        buy_vol = float(np.sum(vols[sides == 'BUY']))
        buy_ratio = buy_vol / total_vol
        ok = self.min_side_ratio <= buy_ratio <= (1.0 - self.min_side_ratio)

        return {
            'ok': bool(ok),
            'avg_vol': float(np.mean(vols)),
            'buy_ratio': round(buy_ratio, 3),
        }

    def _is_chart_calm(self, chart_df: Optional[pd.DataFrame]) -> bool:
        if chart_df is None or len(chart_df) < self.bar_window:
            return False
        recent = chart_df.tail(self.bar_window)
        highs = pd.to_numeric(recent['high'], errors='coerce').to_numpy(dtype=float)
        lows = pd.to_numeric(recent['low'], errors='coerce').to_numpy(dtype=float)
        closes = pd.to_numeric(recent['close'], errors='coerce').to_numpy(dtype=float)
        if np.any(closes <= 0) or np.any(np.isnan(closes)):
            return False
        avg_bar_pct = float(np.mean(((highs - lows) / closes) * 100.0))
        return avg_bar_pct <= self.max_bar_pct

    def _find_densities(self, fg_df: Optional[pd.DataFrame], avg_vol: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        if 'type_cell' in df.columns:
            asks = df[df['type_cell'].isin(['ask', 'bask']) & (df['amount'] > 0)].sort_values('price', ascending=True)
            bids = df[df['type_cell'].isin(['bid', 'bbid']) & (df['amount'] > 0)].sort_values('price', ascending=False)
        else:
            mid = len(df) // 2
            asks = df.iloc[:mid]
            bids = df.iloc[mid:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        step = self.price_step
        dens_thr = max(self.min_density_lots, avg_vol * self.density_mult)

        bid_floor = eff_bid - self.max_depth_steps * step
        ask_ceil = eff_ask + self.max_depth_steps * step

        bid_dens = None
        for _, row in bids[bids['price'] >= bid_floor].iterrows():
            if float(row['amount']) >= dens_thr:
                bid_dens = self._round_price(float(row['price']))
                break

        ask_dens = None
        for _, row in asks[asks['price'] <= ask_ceil].iterrows():
            if float(row['amount']) >= dens_thr:
                ask_dens = self._round_price(float(row['price']))
                break

        buy_level = None
        if bid_dens is not None:
            raw_buy = self._round_price(bid_dens + step)
            min_buy = self._round_price(eff_bid - self.max_offset_steps * step)
            buy_level = self._round_price(min(max(raw_buy, min_buy), eff_bid))

        sell_level = None
        if ask_dens is not None:
            raw_sell = self._round_price(ask_dens - step)
            max_sell = self._round_price(eff_ask + self.max_offset_steps * step)
            sell_level = self._round_price(max(min(raw_sell, max_sell), eff_ask))

        spred_steps = int(round((eff_ask - eff_bid) / step))
        spred_pct = ((eff_ask - eff_bid) / eff_bid) * 100.0

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'bid_dens': bid_dens,
            'ask_dens': ask_dens,
            'buy_level': buy_level,
            'sell_level': sell_level,
            'spred_steps': spred_steps,
            'spred_pct': round(spred_pct, 4),
        }

    def _save_debug_glass(
        self,
        my_orders: List[Tuple[str, float]],
        action: str,
        pos_units: int,
        buy_ratio: float,
    ):
        fg_df = self._last_fg
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        sig = (action, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_khazaddum', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_action'] = action
        snap['meta_pos'] = pos_units
        snap['meta_buy_ratio'] = buy_ratio

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{action}_{p_str}.csv"), index=False)

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        self._last_fg = fg_df

        tape_info = self._analyze_tape(tdata.get('tape'))
        glass = self._find_densities(fg_df, tape_info['avg_vol'])
        if not glass:
            return {'state': 'idle'}

        calm = self._is_chart_calm(tdata.get('chart'))
        can_enter = (
            glass['spred_steps'] >= self.min_spred_steps
            and glass['spred_pct'] >= self.min_spred_pct
            and calm
            and tape_info['ok']
        )

        return {
            'state': 'active',
            'can_enter': bool(can_enter),
            'buy_ratio': tape_info['buy_ratio'],
            'glass': glass,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        glass = pdata['glass']
        buy_ratio = pdata['buy_ratio']
        step = self.price_step or 0.01

        ebid = glass['eff_bid']
        eask = glass['eff_ask']
        buy_lvl = glass['buy_level']
        sell_lvl = glass['sell_level']
        spred_steps = glass['spred_steps']

        if self._in_tight_spread_exit:
            if spred_steps > (self.exit_spred_steps + self.exit_hysteresis_steps):
                self._in_tight_spread_exit = False
        elif spred_steps <= self.exit_spred_steps:
            self._in_tight_spread_exit = True

        # === 1. СОПРОВОЖДЕНИЕ ОТКРЫТОЙ ПОЗИЦИИ ===
        if pos_units > 0:
            support_broken = (
                self._entry_long_support is not None
                and ebid < self._entry_long_support
            )
            if support_broken or self._in_tight_spread_exit or sell_lvl is None:
                pdata['levels']['sell_level'] = glass['best_ask']
                self._entry_long_support = None
                self._save_debug_glass([('SELL', glass['best_ask'])], 'close_long', pos_units, buy_ratio)
                return 'close_long'
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('SELL', sell_lvl)], 'close_long_level', pos_units, buy_ratio)
            return 'close_long_level'

        if pos_units < 0:
            support_broken = (
                self._entry_short_support is not None
                and eask > self._entry_short_support
            )
            if support_broken or self._in_tight_spread_exit or buy_lvl is None:
                pdata['levels']['buy_level'] = glass['best_bid']
                self._entry_short_support = None
                self._save_debug_glass([('BUY', glass['best_bid'])], 'close_short', pos_units, buy_ratio)
                return 'close_short'
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'close_short_level', pos_units, buy_ratio)
            return 'close_short_level'

        # === 2. ПОЗИЦИИ НЕТ ===
        if not pdata['can_enter']:
            self._entry_long_support = None
            self._entry_short_support = None
            self._save_debug_glass([], 'close_all', 0, buy_ratio)
            return 'close_all'

        if self.allow_short == 1:
            if (
                buy_lvl is not None
                and sell_lvl is not None
                and (sell_lvl - buy_lvl) >= self.min_spred_steps * step
            ):
                self._entry_long_support = glass['bid_dens']
                self._entry_short_support = glass['ask_dens']
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass([('BUY', buy_lvl), ('SELL', sell_lvl)], 'spred_all_level', 0, buy_ratio)
                return 'spred_all_level'
            if buy_lvl is not None:
                self._entry_long_support = glass['bid_dens']
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_glass([('BUY', buy_lvl)], 'open_long_level', 0, buy_ratio)
                return 'open_long_level'
            if sell_lvl is not None:
                self._entry_short_support = glass['ask_dens']
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass([('SELL', sell_lvl)], 'open_short_level', 0, buy_ratio)
                return 'open_short_level'
        else:
            if buy_lvl is not None:
                self._entry_long_support = glass['bid_dens']
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_glass([('BUY', buy_lvl)], 'open_long_level', 0, buy_ratio)
                return 'open_long_level'

        self._save_debug_glass([], 'close_all', 0, buy_ratio)
        return 'close_all'


class LTE6b_GOLLUM(BaseTE):
    """
    Робот работы по ритмичному алгоритму в ленте сделок (эволюция LTE5b_SMEAGOL).
    Правки по итогам анализа живых логов (ASTR, OGKB, SNGSP) и запуска в CSTrader:
      1) Единый парсер направления сделок: числовые 0 / 0.0 -> BUY и 1 / 1.0 -> SELL
         (управляется флагом numeric_zero_is_buy), текстовые токены разбираются по смыслу.
      2) Отсев рыночных прострелов (sweep-пачек) с одинаковой миллисекундой: сделки
         с dt <= min_dt_sec (по умолчанию 0.05 с) не считаются отдельными тиками ритмичного бота.
      3) Поиск свежей компактной серии в окне window_sec с проверкой max_mean_dt_sec,
         max_single_gap_sec, max_dt_cv и max_silence_sec.
      4) Ограничение лота алгоритма сверху (max_bot_lot, max_bot_lot_mult), чтобы
         крупные айсберг-разбивки по 100-500 лотов не принимались за мелкого робота.
      5) Фильтр пыли на краю стакана (min_edge_lots), ограничение отступа заявки от края
         (max_offset_steps = 3) и округление цен по шагу.
      6) Снимок стакана хранится в self._last_fg и НЕ кладётся в возвращаемый словарь
         pdata, чтобы JSON-сериализация состояния в CSTrader не падала с TypeError.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        tape_len: int = 80,
        min_bot_lot: float = 3.0,
        max_bot_lot: float = 60.0,
        max_bot_lot_mult: float = 3.0,
        min_bot_prints: int = 4,
        window_sec: float = 30.0,
        min_dt_sec: float = 0.05,
        max_mean_dt_sec: float = 8.0,
        max_single_gap_sec: float = 15.0,
        max_dt_cv: float = 0.65,
        max_silence_sec: float = 12.0,
        density_mult: float = 3.5,
        min_density_lots: float = 100.0,
        max_depth_steps: int = 15,
        step_offset: int = 1,
        min_edge_lots: float = 10.0,
        numeric_zero_is_buy: int = 1,
        debug_glass: int = 0,
        max_offset_steps: int = 3,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.tape_len = int(tape_len)
        self.min_bot_lot = float(min_bot_lot)
        self.max_bot_lot = float(max_bot_lot)
        self.max_bot_lot_mult = float(max_bot_lot_mult)
        self.min_bot_prints = int(min_bot_prints)
        self.window_sec = float(window_sec)
        self.min_dt_sec = float(min_dt_sec)
        self.max_mean_dt_sec = float(max_mean_dt_sec)
        self.max_single_gap_sec = float(max_single_gap_sec)
        self.max_dt_cv = float(max_dt_cv)
        self.max_silence_sec = float(max_silence_sec)
        self.density_mult = float(density_mult)
        self.min_density_lots = float(min_density_lots)
        self.max_depth_steps = int(max_depth_steps)
        self.step_offset = int(step_offset)
        self.min_edge_lots = float(min_edge_lots)
        self.numeric_zero_is_buy = int(numeric_zero_is_buy)
        self.debug_glass = int(debug_glass)
        self.max_offset_steps = max(0, int(max_offset_steps))

        self._last_fg: Optional[pd.DataFrame] = None
        self._locked_tactic: Optional[str] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _parse_sides(self, tape_df: pd.DataFrame) -> np.ndarray:
        col = None
        for candidate in ('side', 'direction', 'dir', 'type'):
            if candidate in tape_df.columns:
                col = candidate
                break
        if col is None:
            return np.full(len(tape_df), 'BUY', dtype=object)

        zero_label = 'BUY' if self.numeric_zero_is_buy == 1 else 'SELL'
        one_label = 'SELL' if self.numeric_zero_is_buy == 1 else 'BUY'

        out: List[str] = []
        for raw in tape_df[col].tolist():
            s = str(raw).strip().upper()
            if s in ('0', '0.0'):
                out.append(zero_label)
            elif s in ('1', '1.0'):
                out.append(one_label)
            elif s in ('BUY', 'B', 'LONG', 'BID'):
                out.append('BUY')
            elif s in ('SELL', 'S', 'SHORT', 'ASK'):
                out.append('SELL')
            else:
                out.append(zero_label)
        return np.asarray(out, dtype=object)

    def _detect_algo_bot(self, tape_df: Optional[pd.DataFrame]) -> Dict[str, Any]:
        empty = {'found': False, 'side': 'NONE', 'lot': 0.0, 'dt': 0.0, 'avg_vol': 0.0}
        if tape_df is None or tape_df.empty:
            return empty

        df = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in df.columns else 'volume'
        df['_vol'] = pd.to_numeric(df[vol_col], errors='coerce').fillna(0.0).round(2)
        df = df[df['_vol'] > 0].copy()
        if len(df) < self.min_bot_prints:
            return empty

        avg_vol = float(df['_vol'].mean())
        empty['avg_vol'] = avg_vol
        if 'time' not in df.columns:
            return empty

        df['_ts'] = pd.to_datetime(df['time'], errors='coerce')
        df = df.dropna(subset=['_ts'])
        if len(df) < self.min_bot_prints:
            return empty

        end_ts = df['_ts'].iloc[-1]
        win_df = df[df['_ts'] >= (end_ts - pd.Timedelta(seconds=self.window_sec))].copy()
        if len(win_df) < self.min_bot_prints:
            return empty

        win_df['_side'] = self._parse_sides(win_df)
        lot_cap = min(self.max_bot_lot, max(self.min_bot_lot, avg_vol * self.max_bot_lot_mult))

        best: Optional[Dict[str, Any]] = None
        for (side, lot), grp in win_df.groupby(['_side', '_vol']):
            if lot < self.min_bot_lot or lot > lot_cap:
                continue
            if len(grp) < self.min_bot_prints:
                continue

            ts_list = grp['_ts'].sort_values().tolist()
            # Схлопываем прострелы по стакану, пришедшие в ту же миллисекунду (dt < min_dt_sec)
            dedup_ts = [ts_list[0]]
            for t in ts_list[1:]:
                if (t - dedup_ts[-1]).total_seconds() >= self.min_dt_sec:
                    dedup_ts.append(t)

            if len(dedup_ts) < self.min_bot_prints:
                continue

            silence = (end_ts - dedup_ts[-1]).total_seconds()
            if silence > self.max_silence_sec:
                continue

            dts = np.asarray(
                [(dedup_ts[i] - dedup_ts[i - 1]).total_seconds() for i in range(1, len(dedup_ts))],
                dtype=float,
            )
            mean_dt = float(np.mean(dts))
            max_gap = float(np.max(dts))
            if mean_dt < self.min_dt_sec or mean_dt > self.max_mean_dt_sec or max_gap > self.max_single_gap_sec:
                continue

            cv = float(np.std(dts) / mean_dt) if mean_dt > 0 else 999.0
            if cv > self.max_dt_cv:
                continue

            cand = {
                'found': True,
                'side': str(side),
                'lot': float(round(lot, 2)),
                'dt': round(mean_dt, 2),
                'count': len(dedup_ts),
                'cv': cv,
                'avg_vol': avg_vol,
            }
            if best is None or (cand['count'], -cand['cv']) > (best['count'], -best['cv']):
                best = cand

        return best if best is not None else empty

    def _analyze_glass(self, fg_df: Optional[pd.DataFrame], avg_vol: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        if 'type_cell' in df.columns:
            asks = df[df['type_cell'].isin(['ask', 'bask']) & (df['amount'] > 0)].sort_values('price', ascending=True)
            bids = df[df['type_cell'].isin(['bid', 'bbid']) & (df['amount'] > 0)].sort_values('price', ascending=False)
        else:
            mid = len(df) // 2
            asks = df.iloc[:mid]
            bids = df.iloc[mid:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        step = self.price_step
        dens_thr = max(self.min_density_lots, avg_vol * self.density_mult)

        bid_floor = eff_bid - self.max_depth_steps * step
        ask_ceil = eff_ask + self.max_depth_steps * step

        bid_dens = None
        for _, row in bids[bids['price'] >= bid_floor].iterrows():
            if float(row['amount']) >= dens_thr:
                bid_dens = self._round_price(float(row['price']))
                break

        ask_dens = None
        for _, row in asks[asks['price'] <= ask_ceil].iterrows():
            if float(row['amount']) >= dens_thr:
                ask_dens = self._round_price(float(row['price']))
                break

        buy_level = None
        if bid_dens is not None:
            raw_buy = self._round_price(bid_dens + self.step_offset * step)
            min_buy = self._round_price(eff_bid - self.max_offset_steps * step)
            buy_level = self._round_price(min(max(raw_buy, min_buy), eff_bid))

        sell_level = None
        if ask_dens is not None:
            raw_sell = self._round_price(ask_dens - self.step_offset * step)
            max_sell = self._round_price(eff_ask + self.max_offset_steps * step)
            sell_level = self._round_price(max(min(raw_sell, max_sell), eff_ask))

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'buy_level': buy_level,
            'sell_level': sell_level,
        }

    def _save_debug_glass(
        self,
        my_orders: List[Tuple[str, float]],
        tactic: str,
        pos_units: int,
        algo: Dict[str, Any],
    ):
        fg_df = self._last_fg
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        sig = (tactic, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_gollum', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}(1)"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tactic'] = tactic
        snap['meta_pos'] = pos_units
        snap['meta_algo_side'] = algo.get('side', 'NONE')
        snap['meta_algo_lot'] = algo.get('lot', 0.0)
        snap['meta_algo_dt'] = algo.get('dt', 0.0)

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tactic}_{p_str}.csv"), index=False)

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        self._last_fg = fg_df

        algo = self._detect_algo_bot(tdata.get('tape'))
        glass = self._analyze_glass(fg_df, algo['avg_vol'])
        if not glass:
            return {'state': 'idle'}

        return {
            'state': 'active',
            'algo': {
                'found': bool(algo['found']),
                'side': algo['side'],
                'lot': float(algo['lot']),
                'dt': float(algo['dt']),
            },
            'glass': glass,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        algo = pdata['algo']
        glass = pdata['glass']
        buy_lvl = glass['buy_level']
        sell_lvl = glass['sell_level']

        # === 1. СОПРОВОЖДЕНИЕ ОТКРЫТОЙ ПОЗИЦИИ ===
        if pos_units > 0:
            target = sell_lvl if sell_lvl is not None else glass['best_ask']
            pdata['levels']['sell_level'] = target
            self._save_debug_glass([('SELL', target)], self._locked_tactic or 'POS_LONG_EXIT', pos_units, algo)
            return 'close_long_level'

        if pos_units < 0:
            target = buy_lvl if buy_lvl is not None else glass['best_bid']
            pdata['levels']['buy_level'] = target
            self._save_debug_glass([('BUY', target)], self._locked_tactic or 'POS_SHORT_EXIT', pos_units, algo)
            return 'close_short_level'

        # === 2. ПОЗИЦИИ НЕТ -> ПОИСК РИТМИЧНОГО АЛГОРИТМА ===
        self._locked_tactic = None
        if not algo['found']:
            self._save_debug_glass([], 'IDLE_NO_ALGO', 0, algo)
            return 'close_all'

        if algo['side'] == 'BUY' and self.allow_short == 1 and sell_lvl is not None:
            self._locked_tactic = 'COUNTER_BUY_BOT'
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('SELL', sell_lvl)], 'COUNTER_BUY_BOT', 0, algo)
            return 'open_short_level'

        if algo['side'] == 'SELL' and buy_lvl is not None:
            self._locked_tactic = 'COUNTER_SELL_BOT'
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'COUNTER_SELL_BOT', 0, algo)
            return 'open_long_level'

        self._save_debug_glass([], 'IDLE_NO_ALGO', 0, algo)
        return 'close_all'



class LTE6c_ANGMAR(BaseTE):
    """
    Робот торговли по дисбалансу потока сделок (эволюция LTE5c_NAZGUL).
    Правки по итогам анализа логов (ASTR, SNGSP) и запуска в CSTrader:
      1) Единый парсер направления сделок: числовые 0 / 0.0 -> BUY и 1 / 1.0 -> SELL
         (управляется флагом numeric_zero_is_buy), текстовые токены разбираются по смыслу.
      2) Временные окна ленты (main_window_sec, exit_window_sec) поверх лимита тиков
         (tape_len), чтобы старые проливы не отравляли текущий дисбаланс.
      3) Расчёт сдвига цены через VWAP первой и последней третей основного окна
         вместо одиночных крайних тиков по 1-2 лота.
      4) Согласованность входа с коротким окном выхода (imb_exit).
      5) Убран pd.DataFrame из возвращаемого словаря pdata (снимок хранится в self._last_fg),
         чтобы JSON-сериализация состояния в CSTrader не падала с TypeError.
      6) Ограничение максимального отступа лимитной заявки от эффективного края стакана
         (max_offset_steps) и округление цен по шагу.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        eff_mode: int = 0,
        tape_len: int = 80,
        exit_tape_len: int = 20,
        main_window_sec: float = 120.0,
        exit_window_sec: float = 30.0,
        min_main_trades: int = 8,
        min_imbalance: float = 0.65,
        exit_imbalance: float = 0.20,
        min_move_steps: float = 4.0,
        step_offset: int = 3,
        max_offset_steps: int = 3,
        min_density_lots: float = 2500.0,
        density_mult: float = 3.5,
        max_depth_steps: int = 16,
        min_edge_lots: float = 10.0,
        numeric_zero_is_buy: int = 1,
        debug_glass: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.eff_mode = int(eff_mode)
        self.tape_len = int(tape_len)
        self.exit_tape_len = int(exit_tape_len)
        self.main_window_sec = float(main_window_sec)
        self.exit_window_sec = float(exit_window_sec)
        self.min_main_trades = int(min_main_trades)
        self.min_imbalance = float(min_imbalance)
        self.exit_imbalance = float(exit_imbalance)
        self.min_move_steps = float(min_move_steps)
        self.step_offset = int(step_offset)
        self.max_offset_steps = max(0, int(max_offset_steps))
        self.min_density_lots = float(min_density_lots)
        self.density_mult = float(density_mult)
        self.max_depth_steps = int(max_depth_steps)
        self.min_edge_lots = float(min_edge_lots)
        self.numeric_zero_is_buy = int(numeric_zero_is_buy)
        self.debug_glass = int(debug_glass)

        self._last_fg: Optional[pd.DataFrame] = None
        self._entry_price_ref: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _parse_sides(self, tape_df: pd.DataFrame) -> np.ndarray:
        col = None
        for candidate in ('side', 'direction', 'dir', 'type'):
            if candidate in tape_df.columns:
                col = candidate
                break
        if col is None:
            return np.full(len(tape_df), 'BUY', dtype=object)

        zero_label = 'BUY' if self.numeric_zero_is_buy == 1 else 'SELL'
        one_label = 'SELL' if self.numeric_zero_is_buy == 1 else 'BUY'

        out: List[str] = []
        for raw in tape_df[col].tolist():
            s = str(raw).strip().upper()
            if s in ('0', '0.0'):
                out.append(zero_label)
            elif s in ('1', '1.0'):
                out.append(one_label)
            elif s in ('BUY', 'B', 'LONG', 'BID'):
                out.append('BUY')
            elif s in ('SELL', 'S', 'SHORT', 'ASK'):
                out.append('SELL')
            else:
                out.append(zero_label)
        return np.asarray(out, dtype=object)

    @staticmethod
    def _vwap(prices: np.ndarray, vols: np.ndarray) -> float:
        total = float(np.sum(vols))
        if total <= 0:
            return float(np.median(prices)) if len(prices) else 0.0
        return float(np.sum(prices * vols) / total)

    @staticmethod
    def _calc_imbalance(sides: np.ndarray, vols: np.ndarray) -> float:
        total = float(np.sum(vols))
        if total <= 0:
            return 0.0
        buy_vol = float(np.sum(vols[sides == 'BUY']))
        sell_vol = float(np.sum(vols[sides == 'SELL']))
        return float((buy_vol - sell_vol) / total)

    def _analyze_tape(self, tape_df: Optional[pd.DataFrame]) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty:
            return {'ok': False}

        df = tape_df.tail(max(self.tape_len, self.exit_tape_len)).copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        vol_col = 'amount' if 'amount' in df.columns else 'volume'
        df['_vol'] = pd.to_numeric(df[vol_col], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])
        df = df[df['_vol'] > 0]
        if df.empty:
            return {'ok': False}

        if 'time' in df.columns:
            ts = pd.to_datetime(df['time'], errors='coerce')
            valid_ts = ts.dropna()
            if not valid_ts.empty:
                end_ts = valid_ts.iloc[-1]
                df['_ts'] = ts
                main_df = df[df['_ts'] >= (end_ts - pd.Timedelta(seconds=self.main_window_sec))].tail(self.tape_len)
                exit_df = df[df['_ts'] >= (end_ts - pd.Timedelta(seconds=self.exit_window_sec))].tail(self.exit_tape_len)
            else:
                main_df = df.tail(self.tape_len)
                exit_df = df.tail(self.exit_tape_len)
        else:
            main_df = df.tail(self.tape_len)
            exit_df = df.tail(self.exit_tape_len)

        if len(main_df) < self.min_main_trades:
            return {'ok': False}
        if exit_df.empty:
            exit_df = main_df.tail(self.exit_tape_len)

        main_prices = main_df['price'].to_numpy(dtype=float)
        main_vols = main_df['_vol'].to_numpy(dtype=float)
        main_sides = self._parse_sides(main_df)

        exit_vols = exit_df['_vol'].to_numpy(dtype=float)
        exit_sides = self._parse_sides(exit_df)

        imb_main = self._calc_imbalance(main_sides, main_vols)
        imb_exit = self._calc_imbalance(exit_sides, exit_vols)

        third = max(1, len(main_prices) // 3)
        start_vwap = self._vwap(main_prices[:third], main_vols[:third])
        end_vwap = self._vwap(main_prices[-third:], main_vols[-third:])
        step = self.price_step or 0.01
        move_steps = (end_vwap - start_vwap) / step

        return {
            'ok': True,
            'imb_main': round(imb_main, 3),
            'imb_exit': round(imb_exit, 3),
            'move_steps': round(float(move_steps), 1),
            'avg_vol': float(np.mean(main_vols)),
        }

    def _analyze_glass(self, fg_df: Optional[pd.DataFrame], avg_vol: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        if 'type_cell' in df.columns:
            asks = df[df['type_cell'].isin(['ask', 'bask']) & (df['amount'] > 0)].sort_values('price', ascending=True)
            bids = df[df['type_cell'].isin(['bid', 'bbid']) & (df['amount'] > 0)].sort_values('price', ascending=False)
        else:
            mid = len(df) // 2
            asks = df.iloc[:mid]
            bids = df.iloc[mid:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        step = self.price_step
        dens_thr = max(self.min_density_lots, avg_vol * self.density_mult)

        bid_floor = eff_bid - self.max_depth_steps * step
        ask_ceil = eff_ask + self.max_depth_steps * step

        bid_dens = None
        for _, row in bids[bids['price'] >= bid_floor].iterrows():
            if float(row['amount']) >= dens_thr:
                bid_dens = self._round_price(float(row['price']))
                break

        ask_dens = None
        for _, row in asks[asks['price'] <= ask_ceil].iterrows():
            if float(row['amount']) >= dens_thr:
                ask_dens = self._round_price(float(row['price']))
                break

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'bid_dens': bid_dens,
            'ask_dens': ask_dens,
        }

    def _clamp_buy_level(self, target: float, eff_bid: float) -> float:
        step = self.price_step or 0.01
        min_allowed = self._round_price(eff_bid - self.max_offset_steps * step)
        clamped = min(max(target, min_allowed), eff_bid)
        return self._round_price(clamped)

    def _clamp_sell_level(self, target: float, eff_ask: float) -> float:
        step = self.price_step or 0.01
        max_allowed = self._round_price(eff_ask + self.max_offset_steps * step)
        clamped = max(min(target, max_allowed), eff_ask)
        return self._round_price(clamped)

    def _save_debug_glass(
        self,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        tape_info: Dict[str, Any],
    ):
        fg_df = self._last_fg
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        sig = (tag, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_angmar', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}(1)"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tag'] = tag
        snap['meta_pos'] = pos_units
        snap['meta_imb_main'] = tape_info.get('imb_main', 0.0)
        snap['meta_imb_exit'] = tape_info.get('imb_exit', 0.0)
        snap['meta_move_steps'] = tape_info.get('move_steps', 0.0)

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_{p_str}.csv"), index=False)

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        self._last_fg = fg_df

        tape_info = self._analyze_tape(tdata.get('tape'))
        if not tape_info.get('ok'):
            return {'state': 'idle'}

        glass = self._analyze_glass(fg_df, tape_info['avg_vol'])
        if not glass:
            return {'state': 'idle'}

        return {
            'state': 'active',
            'tape': tape_info,
            'glass': glass,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        tape = pdata['tape']
        glass = pdata['glass']
        step = self.price_step or 0.01

        imb_main = tape['imb_main']
        imb_exit = tape['imb_exit']
        move_steps = tape['move_steps']
        ebid = glass['eff_bid']
        eask = glass['eff_ask']

        # === 1. СОПРОВОЖДЕНИЕ ОТКРЫТОЙ ПОЗИЦИИ ===
        if pos_units > 0:
            if imb_exit <= -self.min_imbalance:
                sell_lvl = glass['best_ask']
                pdata['levels']['sell_level'] = sell_lvl
                self._entry_price_ref = None
                self._save_debug_glass([('SELL', sell_lvl)], 'EXIT_LONG_STOP', pos_units, tape)
                return 'close_long'
            if imb_exit < self.exit_imbalance:
                sell_lvl = glass['best_ask']
                pdata['levels']['sell_level'] = sell_lvl
                self._entry_price_ref = None
                self._save_debug_glass([('SELL', sell_lvl)], 'EXIT_LONG_EXHAUST', pos_units, tape)
                return 'close_long'
            raw_sell = (
                self._round_price(glass['ask_dens'] - step)
                if glass['ask_dens'] is not None
                else self._round_price(eask + self.step_offset * step)
            )
            sell_lvl = self._clamp_sell_level(raw_sell, eask)
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('SELL', sell_lvl)], 'HOLD_LONG_FLOW', pos_units, tape)
            return 'close_long_level'

        if pos_units < 0:
            if imb_exit >= self.min_imbalance:
                buy_lvl = glass['best_bid']
                pdata['levels']['buy_level'] = buy_lvl
                self._entry_price_ref = None
                self._save_debug_glass([('BUY', buy_lvl)], 'EXIT_SHORT_STOP', pos_units, tape)
                return 'close_short'
            if imb_exit > -self.exit_imbalance:
                buy_lvl = glass['best_bid']
                pdata['levels']['buy_level'] = buy_lvl
                self._entry_price_ref = None
                self._save_debug_glass([('BUY', buy_lvl)], 'EXIT_SHORT_EXHAUST', pos_units, tape)
                return 'close_short'
            raw_buy = (
                self._round_price(glass['bid_dens'] + step)
                if glass['bid_dens'] is not None
                else self._round_price(ebid - self.step_offset * step)
            )
            buy_lvl = self._clamp_buy_level(raw_buy, ebid)
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'HOLD_SHORT_FLOW', pos_units, tape)
            return 'close_short_level'

        # === 2. ПОЗИЦИИ НЕТ -> ВХОД ПО СОГЛАСОВАННОМУ ПОТОКУ ===
        self._entry_price_ref = None

        long_flow = (
            imb_main >= self.min_imbalance
            and move_steps >= self.min_move_steps
            and (self.eff_mode != 0 or imb_exit >= self.exit_imbalance)
        )
        short_flow = (
            self.allow_short == 1
            and imb_main <= -self.min_imbalance
            and move_steps <= -self.min_move_steps
            and (self.eff_mode != 0 or imb_exit <= -self.exit_imbalance)
        )

        if long_flow:
            base_buy = (
                self._round_price(glass['bid_dens'] + step)
                if glass['bid_dens'] is not None
                else self._round_price(ebid - self.step_offset * step)
            )
            buy_lvl = self._clamp_buy_level(base_buy, ebid)
            self._entry_price_ref = buy_lvl
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'STEP_LONG_FLOW', 0, tape)
            return 'open_long_level'

        if short_flow:
            base_sell = (
                self._round_price(glass['ask_dens'] - step)
                if glass['ask_dens'] is not None
                else self._round_price(eask + self.step_offset * step)
            )
            sell_lvl = self._clamp_sell_level(base_sell, eask)
            self._entry_price_ref = sell_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('SELL', sell_lvl)], 'STEP_SHORT_FLOW', 0, tape)
            return 'open_short_level'

        self._save_debug_glass([], 'IDLE', 0, tape)
        return 'close_all'

class LTE6d_PENDALF(BaseTE):
    """
    Робот торговли отскоков в коридоре между крупными плотностями (плитами)
    в стакане (эволюция LTE5d_GANDALF).
    Правки по итогам анализа логов (APTK, ASTR, OGKB) и запуска в CSTrader:
      1) Отсев пылевых уровней (min_level_lots) перед расчётом квантиля и абсолютный пол
         (min_wall_lots), чтобы заявки по 1-5 лотов не занижали перцентиль.
      2) Гистерезис удержания уже выбранной плиты (wall_keep_ratio): пока текущая плита
         стоит в рабочей зоне и её объём >= wall_thr * wall_keep_ratio, робот не бросает её
         при мелком колебании квантиля.
      3) Защита от перескока на пограничную ступеньку ближе к спреду (wall_switch_mult):
         перестановка ближе к спреду выполняется только при объёме >= wall_thr * wall_switch_mult.
      4) Фильтр пылевых заявок на краю стакана (min_edge_lots), отсев пустых строк spred,
         контроль min_corridor_pct и единое округление цен по шагу цены.
      5) Снимок стакана хранится в self._last_fg и НЕ кладётся в возвращаемый словарь
         pdata, чтобы JSON-сериализация состояния в CSTrader не падала с TypeError.
      6) Сигнатура из 15 аргументов после (symbol, price_step, mode) сохранена 1-в-1.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        wall_quantile: float = 0.90,
        max_depth_pct: float = 2.0,
        min_corridor_pct: float = 0.25,
        min_level_lots: float = 10.0,
        min_wall_lots: float = 50.0,
        min_edge_lots: float = 10.0,
        wall_keep_ratio: float = 0.80,
        wall_switch_mult: float = 1.15,
        trend_window: int = 20,
        max_range_pct: float = 1.5,
        max_er: float = 0.35,
        debug_glass: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.wall_quantile = float(wall_quantile)
        self.max_depth_pct = float(max_depth_pct)
        self.min_corridor_pct = float(min_corridor_pct)
        self.min_level_lots = float(min_level_lots)
        self.min_wall_lots = float(min_wall_lots)
        self.min_edge_lots = float(min_edge_lots)
        self.wall_keep_ratio = float(wall_keep_ratio)
        self.wall_switch_mult = float(wall_switch_mult)
        self.trend_window = int(trend_window)
        self.max_range_pct = float(max_range_pct)
        self.max_er = float(max_er)
        self.debug_glass = int(debug_glass)

        self._last_fg: Optional[pd.DataFrame] = None
        self._locked_bid_wall: Optional[float] = None
        self._locked_ask_wall: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _save_debug_glass(
        self,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        walls_info: Dict[str, Any],
    ):
        fg_df = self._last_fg
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        sig = (tag, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_pendalf', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tag'] = tag
        snap['meta_pos'] = pos_units
        snap['meta_wall_thr'] = round(walls_info.get('wall_thr', 0.0), 1)
        snap['meta_bid_wall'] = f"{walls_info.get('bid_wall_price')} ({walls_info.get('bid_wall_vol', 0):.0f})"
        snap['meta_ask_wall'] = f"{walls_info.get('ask_wall_price')} ({walls_info.get('ask_wall_vol', 0):.0f})"

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_{p_str}.csv"), index=False)

    def _is_market_calm(self, chart_df: Optional[pd.DataFrame]) -> bool:
        if chart_df is None or len(chart_df) < self.trend_window + 1:
            return False

        recent = chart_df.tail(self.trend_window + 1)
        closes = recent['close'].to_numpy(dtype=float)
        highs = recent['high'].to_numpy(dtype=float)
        lows = recent['low'].to_numpy(dtype=float)

        cur_close = closes[-1]
        if cur_close <= 0:
            return False

        range_pct = ((np.max(highs[1:]) - np.min(lows[1:])) / cur_close) * 100.0
        if range_pct > self.max_range_pct:
            return False

        net_change = abs(closes[-1] - closes[0])
        sum_steps = float(np.sum(np.abs(np.diff(closes))))
        er = (net_change / sum_steps) if sum_steps > 0 else 0.0
        return er <= self.max_er

    def _select_wall_with_hysteresis(
        self,
        zone_df: pd.DataFrame,
        locked_price: Optional[float],
        wall_thr: float,
        is_bid: bool,
    ) -> Tuple[Optional[float], float]:
        step = self.price_step or 0.01
        keep_thr = wall_thr * self.wall_keep_ratio
        switch_thr = wall_thr * self.wall_switch_mult

        locked_valid = False
        locked_vol = 0.0
        if locked_price is not None:
            match = zone_df[(zone_df['price'] - locked_price).abs() < (step * 0.25)]
            if not match.empty:
                v = float(match['amount'].iloc[0])
                if v >= keep_thr:
                    locked_valid = True
                    locked_vol = v

        if locked_valid and locked_price is not None:
            closer_rows = (
                zone_df[zone_df['price'] > locked_price + step * 0.25]
                if is_bid
                else zone_df[zone_df['price'] < locked_price - step * 0.25]
            )
            for _, row in closer_rows.iterrows():
                v = float(row['amount'])
                if v >= switch_thr:
                    return self._round_price(float(row['price'])), v
            return self._round_price(locked_price), locked_vol

        for _, row in zone_df.iterrows():
            v = float(row['amount'])
            if v >= wall_thr:
                return self._round_price(float(row['price'])), v

        return None, 0.0

    def _find_walls_by_quantile(self, fg_df: Optional[pd.DataFrame]) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        if 'type_cell' in df.columns:
            asks = df[df['type_cell'].isin(['ask', 'bask']) & (df['amount'] > 0)].sort_values('price', ascending=True)
            bids = df[df['type_cell'].isin(['bid', 'bbid']) & (df['amount'] > 0)].sort_values('price', ascending=False)
        else:
            mid_idx = len(df) // 2
            asks = df.iloc[:mid_idx]
            bids = df.iloc[mid_idx:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        min_bid_price = eff_bid * (1.0 - self.max_depth_pct / 100.0)
        max_ask_price = eff_ask * (1.0 + self.max_depth_pct / 100.0)

        bids_in_zone = bids[bids['price'] >= min_bid_price]
        asks_in_zone = asks[asks['price'] <= max_ask_price]

        zone_vols = pd.concat([bids_in_zone['amount'], asks_in_zone['amount']]).astype(float)
        zone_vols = zone_vols[zone_vols >= self.min_level_lots]
        if len(zone_vols) < 4:
            return {}

        q_thr = float(np.quantile(zone_vols, self.wall_quantile))
        wall_thr = max(self.min_wall_lots, q_thr)
        if wall_thr <= 0:
            return {}

        bid_wall_price, bid_wall_vol = self._select_wall_with_hysteresis(
            bids_in_zone, self._locked_bid_wall, wall_thr, is_bid=True
        )
        ask_wall_price, ask_wall_vol = self._select_wall_with_hysteresis(
            asks_in_zone, self._locked_ask_wall, wall_thr, is_bid=False
        )
        self._locked_bid_wall = bid_wall_price
        self._locked_ask_wall = ask_wall_price

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'wall_thr': round(wall_thr, 1),
            'bid_wall_price': bid_wall_price,
            'bid_wall_vol': round(bid_wall_vol, 1),
            'ask_wall_price': ask_wall_price,
            'ask_wall_vol': round(ask_wall_vol, 1),
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        self._last_fg = fg_df

        walls = self._find_walls_by_quantile(fg_df)
        if not walls or not self.price_step:
            return {'state': 'idle'}

        is_calm = self._is_market_calm(tdata.get('chart'))
        return {
            'state': 'active',
            'is_calm': bool(is_calm),
            'walls': walls,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        walls = pdata['walls']
        is_calm = pdata['is_calm']
        ebid = walls['eff_bid']
        eask = walls['eff_ask']
        bid_w_p = walls['bid_wall_price']
        ask_w_p = walls['ask_wall_price']
        step = self.price_step or 0.01

        buy_lvl = min(self._round_price(bid_w_p + step), ebid) if bid_w_p is not None else None
        sell_lvl = max(self._round_price(ask_w_p - step), eask) if ask_w_p is not None else None

        corridor_ok = (
            bid_w_p is not None
            and ask_w_p is not None
            and bid_w_p > 0
            and (((ask_w_p - bid_w_p) / bid_w_p) * 100.0) >= self.min_corridor_pct
        )

        # === 1. СОПРОВОЖДЕНИЕ ПОЗИЦИИ ===
        if pos_units > 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None and corridor_ok:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass([('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_LONG_CORRIDOR', pos_units, walls)
                return 'spred_all_level'
            elif sell_lvl is not None:
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass([('SELL', sell_lvl)], 'POS_LONG_EXIT_WALL', pos_units, walls)
                return 'close_long_level'
            return None

        if pos_units < 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None and corridor_ok:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass([('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_SHORT_CORRIDOR', pos_units, walls)
                return 'spred_all_level'
            elif buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_glass([('BUY', buy_lvl)], 'POS_SHORT_EXIT_WALL', pos_units, walls)
                return 'close_short_level'
            return None

        # === 2. ПОЗИЦИИ НЕТ -> ПРОВЕРЯЕМ СПОКОЙСТВИЕ И КОРИДОР ===
        if not is_calm or buy_lvl is None or sell_lvl is None:
            self._save_debug_glass([], 'IDLE_TREND_OR_NO_WALLS', 0, walls)
            return 'close_all'

        if not corridor_ok:
            self._save_debug_glass([], 'IDLE_NARROW_CORRIDOR', 0, walls)
            return 'close_all'

        if self.allow_short == 1:
            pdata['levels']['buy_level'] = buy_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('BUY', buy_lvl), ('SELL', sell_lvl)], 'ENTER_BOTH_WALLS', 0, walls)
            return 'spred_all_level'
        else:
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'ENTER_BID_WALL', 0, walls)
            return 'open_long_level'

class LTE6e_COMMUNISMGHOST(BaseTE):
    """
    Робот торговли отскоков от кластерных уровней объёма (эволюция LTE5e_BALROG).
    Правки по итогам анализа логов (APTK, ASTR, OGKB) и запуска в CSTrader:
      1) Мёртвая зона переворота кластера (flip_buffer_steps): один и тот же уровень
         не перекидывается мгновенно между поддержкой и сопротивлением на 1 тике.
      2) Фиксация уровня входа и минимальная дистанция до встречного тейка (min_target_steps).
      3) Сглаженный порог кластера с отсевом мелкого шума (min_cluster_vol) и ограничением
         выбросов (median_mult, outlier_cap_mult) плюс гистерезис удержания (keep_ratio).
      4) Фильтр пылевых заявок на краю стакана (min_edge_lots) и округление цен по шагу.
      5) Снимок стакана хранится в self._last_fg (не кладётся в возвращаемый словарь pdata),
         чтобы JSON-сериализация состояния в CSTrader не падала с TypeError.
      6) Ограничение максимального отступа лимитки от эффективного края (max_offset_steps = 6),
         чтобы заявки не улетали на 12-20 шагов при пробое или истощении кластера.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        cluster_quantile: float = 0.88,
        median_mult: float = 3.0,
        outlier_cap_mult: float = 2.5,
        max_depth_pct: float = 2.0,
        min_cluster_vol: float = 100.0,
        min_edge_lots: float = 10.0,
        flip_buffer_steps: int = 2,
        min_target_steps: int = 3,
        keep_ratio: float = 0.80,
        debug_glass: int = 0,
        max_offset_steps: int = 6,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.cluster_quantile = float(cluster_quantile)
        self.median_mult = float(median_mult)
        self.outlier_cap_mult = float(outlier_cap_mult)
        self.max_depth_pct = float(max_depth_pct)
        self.min_cluster_vol = float(min_cluster_vol)
        self.min_edge_lots = float(min_edge_lots)
        self.flip_buffer_steps = int(flip_buffer_steps)
        self.min_target_steps = int(min_target_steps)
        self.keep_ratio = float(keep_ratio)
        self.debug_glass = int(debug_glass)
        self.max_offset_steps = max(0, int(max_offset_steps))

        self._last_fg: Optional[pd.DataFrame] = None
        self._sup_lvl: Optional[float] = None
        self._res_lvl: Optional[float] = None
        self._entry_lvl: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _clamp_buy(self, target: float, eff_bid: float) -> float:
        step = self.price_step or 0.01
        floor_price = self._round_price(eff_bid - self.max_offset_steps * step)
        return self._round_price(min(max(target, floor_price), eff_bid))

    def _clamp_sell(self, target: float, eff_ask: float) -> float:
        step = self.price_step or 0.01
        ceil_price = self._round_price(eff_ask + self.max_offset_steps * step)
        return self._round_price(max(min(target, ceil_price), eff_ask))

    def _build_cluster_profile(
        self,
        fg_df: pd.DataFrame,
        tape_df: Optional[pd.DataFrame],
        eff_bid: float,
        eff_ask: float,
    ) -> Tuple[Dict[float, float], float]:
        profile: Dict[float, float] = {}

        if tape_df is not None and not tape_df.empty:
            tdf = tape_df.copy()
            tdf['price'] = pd.to_numeric(tdf['price'], errors='coerce')
            vol_col = 'amount' if 'amount' in tdf.columns else 'volume'
            tdf['_vol'] = pd.to_numeric(tdf[vol_col], errors='coerce').fillna(0.0)
            tdf = tdf.dropna(subset=['price'])
            tdf = tdf[tdf['_vol'] > 0]
            for p, v in zip(tdf['price'].tolist(), tdf['_vol'].tolist()):
                rp = self._round_price(float(p))
                profile[rp] = profile.get(rp, 0.0) + float(v)

        for p, v in zip(fg_df['price'].tolist(), fg_df['amount'].tolist()):
            if v > 0:
                rp = self._round_price(float(p))
                profile[rp] = profile.get(rp, 0.0) + float(v)

        low_bound = eff_bid * (1.0 - self.max_depth_pct / 100.0)
        high_bound = eff_ask * (1.0 + self.max_depth_pct / 100.0)
        zone_profile = {
            p: v for p, v in profile.items()
            if low_bound <= p <= high_bound and v >= self.min_cluster_vol
        }
        if not zone_profile:
            return {}, self.min_cluster_vol

        vals = np.asarray(list(zone_profile.values()), dtype=float)
        med = float(np.median(vals))
        capped = np.minimum(vals, max(med * self.outlier_cap_mult, self.min_cluster_vol))
        q_val = float(np.quantile(capped, self.cluster_quantile))
        cl_thr = max(self.min_cluster_vol, med * self.median_mult, q_val)
        return zone_profile, cl_thr

    def _save_debug_glass(
        self,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        info: Dict[str, Any],
    ):
        fg_df = self._last_fg
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        sig = (tag, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_communismghost', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tag'] = tag
        snap['meta_pos'] = pos_units
        snap['meta_cl_thr'] = round(info.get('cl_thr', 0.0), 1)
        snap['meta_sup_lvl'] = f"{info.get('sup_lvl')} ({info.get('sup_vol', 0):.0f})"
        snap['meta_res_lvl'] = f"{info.get('res_lvl')} ({info.get('res_vol', 0):.0f})"

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_{p_str}.csv"), index=False)

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        self._last_fg = fg_df
        if fg_df is None or fg_df.empty or not self.price_step:
            return {'state': 'idle'}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        if 'type_cell' in df.columns:
            asks = df[df['type_cell'].isin(['ask', 'bask']) & (df['amount'] > 0)].sort_values('price', ascending=True)
            bids = df[df['type_cell'].isin(['bid', 'bbid']) & (df['amount'] > 0)].sort_values('price', ascending=False)
        else:
            mid = len(df) // 2
            asks = df.iloc[:mid]
            bids = df.iloc[mid:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {'state': 'idle'}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {'state': 'idle'}

        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        eff_bid = self._round_price(eff_bid)
        eff_ask = self._round_price(eff_ask)
        step = self.price_step
        flip_buf = self.flip_buffer_steps * step

        zone_profile, cl_thr = self._build_cluster_profile(df, tdata.get('tape'), eff_bid, eff_ask)
        keep_thr = cl_thr * self.keep_ratio

        sup_lvl: Optional[float] = None
        sup_vol = 0.0
        if (
            self._sup_lvl is not None
            and self._sup_lvl <= eff_bid - flip_buf
            and zone_profile.get(self._sup_lvl, 0.0) >= keep_thr
        ):
            sup_lvl = self._sup_lvl
            sup_vol = zone_profile[self._sup_lvl]
        else:
            sup_cands = [
                (p, v) for p, v in zone_profile.items()
                if p <= eff_bid - flip_buf and v >= cl_thr and p != self._res_lvl
            ]
            if sup_cands:
                sup_lvl, sup_vol = max(sup_cands, key=lambda kv: kv[0])

        res_lvl: Optional[float] = None
        res_vol = 0.0
        if (
            self._res_lvl is not None
            and self._res_lvl >= eff_ask + flip_buf
            and zone_profile.get(self._res_lvl, 0.0) >= keep_thr
        ):
            res_lvl = self._res_lvl
            res_vol = zone_profile[self._res_lvl]
        else:
            res_cands = [
                (p, v) for p, v in zone_profile.items()
                if p >= eff_ask + flip_buf and v >= cl_thr and p != self._sup_lvl
            ]
            if res_cands:
                res_lvl, res_vol = min(res_cands, key=lambda kv: kv[0])

        self._sup_lvl = sup_lvl
        self._res_lvl = res_lvl

        return {
            'state': 'active',
            'info': {
                'best_bid': self._round_price(best_bid),
                'best_ask': self._round_price(best_ask),
                'eff_bid': eff_bid,
                'eff_ask': eff_ask,
                'cl_thr': round(cl_thr, 1),
                'sup_lvl': sup_lvl,
                'sup_vol': round(sup_vol, 1),
                'res_lvl': res_lvl,
                'res_vol': round(res_vol, 1),
            },
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        info = pdata['info']
        step = self.price_step or 0.01
        ebid = info['eff_bid']
        eask = info['eff_ask']
        sup_lvl = info['sup_lvl']
        res_lvl = info['res_lvl']
        min_dist = self.min_target_steps * step

        buy_lvl = self._clamp_buy(sup_lvl + step, ebid) if sup_lvl is not None else None
        sell_lvl = self._clamp_sell(res_lvl - step, eask) if res_lvl is not None else None

        # === 1. СОПРОВОЖДЕНИЕ ОТКРЫТОЙ ПОЗИЦИИ ===
        if pos_units > 0:
            if sell_lvl is not None and (self._entry_lvl is None or sell_lvl >= self._entry_lvl + min_dist):
                target_sell = sell_lvl
            else:
                fallback = (self._entry_lvl + min_dist) if self._entry_lvl is not None else eask
                target_sell = self._clamp_sell(fallback, eask)
            pdata['levels']['sell_level'] = target_sell
            self._save_debug_glass([('SELL', target_sell)], 'POS_LONG_EXIT_CL', pos_units, info)
            return 'close_long_level'

        if pos_units < 0:
            if buy_lvl is not None and (self._entry_lvl is None or buy_lvl <= self._entry_lvl - min_dist):
                target_buy = buy_lvl
            else:
                fallback = (self._entry_lvl - min_dist) if self._entry_lvl is not None else ebid
                target_buy = self._clamp_buy(fallback, ebid)
            pdata['levels']['buy_level'] = target_buy
            self._save_debug_glass([('BUY', target_buy)], 'POS_SHORT_EXIT_CL', pos_units, info)
            return 'close_short_level'

        # === 2. ПОЗИЦИИ НЕТ ===
        self._entry_lvl = None

        if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None and (sell_lvl - buy_lvl) >= min_dist:
            self._entry_lvl = buy_lvl
            pdata['levels']['buy_level'] = buy_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('BUY', buy_lvl), ('SELL', sell_lvl)], 'ENTER_BOTH_CL', 0, info)
            return 'spred_all_level'

        if buy_lvl is not None:
            self._entry_lvl = buy_lvl
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass([('BUY', buy_lvl)], 'ENTER_SUP_CL', 0, info)
            return 'open_long_level'

        if self.allow_short == 1 and sell_lvl is not None:
            self._entry_lvl = sell_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass([('SELL', sell_lvl)], 'ENTER_RES_CL', 0, info)
            return 'open_short_level'

        self._save_debug_glass([], 'IDLE_NO_CLUSTER', 0, info)
        return 'close_all'
