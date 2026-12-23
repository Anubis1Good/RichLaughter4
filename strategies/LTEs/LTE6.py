import os
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from strategies.BaseTE import BaseTE


class LTE6a_KHAZADDUM(BaseTE):
    """
    Улучшенный сборщик спреда от локальных плотностей в стакане (эволюция LTE5a_MORIA).
    Основные доработки:
      1) Округление расчётных цен по шагу цены (decimals), без хвостов float.
      2) Игнорирование пылевых заявок на краю стакана (min_edge_lots) при расчёте эффективного
         спреда и края выхода, чтобы 1-5 лотов не срывали тейк на несколько шагов.
      3) Гистерезис на выход по сжатию спреда (exit_spred_steps и exit_hysteresis_steps),
         исключающий дребезг между close_*_level и close_*_edge.
      4) Отдельная фиксация опорных плотностей для лонга и шорта (long_support_price и
         short_support_price) только в момент фактического входа в позицию.
      5) Устойчивость к кратковременному исчезновению встречной плотности при выходе.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 0,
        min_spred_steps: int = 4,
        min_spred_pct: float = 0.12,
        max_bar_pct: float = 0.60,
        bar_window: int = 12,
        tape_len: int = 40,
        min_side_ratio: float = 0.25,
        density_mult: float = 4.0,
        min_density_lots: int = 15,
        max_depth_steps: int = 10,
        exit_spred_steps: int = 2,
        exit_hysteresis_steps: int = 1,
        min_edge_lots: int = 10,
        debug_glass: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
            'tapes': [self.symbol],
            'spred': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.min_spred_steps = int(min_spred_steps)
        self.min_spred_pct = float(min_spred_pct)
        self.max_bar_pct = float(max_bar_pct)
        self.bar_window = int(bar_window)
        self.tape_len = int(tape_len)
        self.min_side_ratio = float(min_side_ratio)
        self.density_mult = float(density_mult)
        self.min_density_lots = float(min_density_lots)
        self.max_depth_steps = int(max_depth_steps)
        self.exit_spred_steps = int(exit_spred_steps)
        self.exit_hysteresis_steps = max(0, int(exit_hysteresis_steps))
        self.min_edge_lots = float(min_edge_lots)
        self.debug_glass = int(debug_glass)

        self.long_support_price: Optional[float] = None
        self.short_support_price: Optional[float] = None
        self._pending_long_support: Optional[float] = None
        self._pending_short_support: Optional[float] = None
        self._edge_exit_active: bool = False
        self._last_pos_units: int = 0
        self._last_debug_state: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _save_debug_glass_snapshot(
        self,
        fg_df: pd.DataFrame,
        my_orders: list,
        action_label: str,
        pos_units: int,
        tape_info: Dict[str, Any],
    ):
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        state_key = (action_label, tuple(my_orders), pos_units)
        if state_key == self._last_debug_state:
            return
        self._last_debug_state = state_key

        out_dir = os.path.join('_logs', 'debug_khazaddum_glass', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            tag = f"MY_{side}"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {tag}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = tag
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_action'] = action_label
        snap['meta_pos'] = pos_units
        snap['meta_buy_ratio'] = round(tape_info.get('buy_ratio', 0.0), 3)

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        price_tag = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        fname = f"{ts}_{action_label}_{price_tag}.csv"
        snap.to_csv(os.path.join(out_dir, fname), index=False)

    def _analyze_tape(self, tape_df: pd.DataFrame) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty or len(tape_df) < 10:
            return {'ok': False, 'avg_vol': 1.0, 'buy_ratio': 0.5}

        recent = tape_df.tail(self.tape_len)
        vol_col = 'amount' if 'amount' in recent.columns else 'volume'
        vols = pd.to_numeric(recent[vol_col], errors='coerce').fillna(0.0)
        total_vol = float(vols.sum())
        if total_vol <= 0:
            return {'ok': False, 'avg_vol': 1.0, 'buy_ratio': 0.5}

        avg_vol = float(vols.mean())

        if 'direction' in recent.columns:
            dir_str = recent['direction'].astype(str).str.upper()
            buy_mask = dir_str.isin(['BUY', '1', 'B', 'LONG'])
            buy_vol = float(vols[buy_mask].sum())
        elif 'side' in recent.columns:
            side_str = recent['side'].astype(str).str.upper()
            buy_mask = side_str.isin(['BUY', '1', 'B', 'LONG'])
            buy_vol = float(vols[buy_mask].sum())
        else:
            diffs = pd.to_numeric(recent['price'], errors='coerce').diff().fillna(0.0)
            buy_vol = float(vols[diffs >= 0].sum())

        buy_ratio = buy_vol / total_vol
        is_two_sided = self.min_side_ratio <= buy_ratio <= (1.0 - self.min_side_ratio)

        return {
            'ok': is_two_sided,
            'avg_vol': max(avg_vol, 1.0),
            'buy_ratio': buy_ratio,
        }

    def _is_chart_calm(self, chart_df: pd.DataFrame) -> bool:
        if chart_df is None or len(chart_df) < self.bar_window:
            return False
        recent = chart_df.tail(self.bar_window)
        bar_pcts = ((recent['high'] - recent['low']) / recent['close'].replace(0, np.nan)) * 100.0
        return float(bar_pcts.mean()) <= self.max_bar_pct

    def _find_densities(self, fg_df: pd.DataFrame, density_thr: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        step = self.price_step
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

        # Эффективные края стакана без пылевых заявок (1-5 лотов)
        sig_asks = asks[asks['amount'] >= self.min_edge_lots]
        sig_bids = bids[bids['amount'] >= self.min_edge_lots]
        eff_ask = float(sig_asks['price'].iloc[0]) if not sig_asks.empty else best_ask
        eff_bid = float(sig_bids['price'].iloc[0]) if not sig_bids.empty else best_bid
        if eff_ask <= eff_bid:
            eff_bid, eff_ask = best_bid, best_ask

        bid_dens_price, bid_dens_vol = None, 0.0
        max_bid_depth = eff_bid - self.max_depth_steps * step
        for _, row in bids.iterrows():
            p = float(row['price'])
            v = float(row['amount'])
            if p < max_bid_depth:
                break
            if v >= density_thr:
                bid_dens_price = self._round_price(p)
                bid_dens_vol = v
                break

        ask_dens_price, ask_dens_vol = None, 0.0
        max_ask_depth = eff_ask + self.max_depth_steps * step
        for _, row in asks.iterrows():
            p = float(row['price'])
            v = float(row['amount'])
            if p > max_ask_depth:
                break
            if v >= density_thr:
                ask_dens_price = self._round_price(p)
                ask_dens_vol = v
                break

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'bid_dens_price': bid_dens_price,
            'bid_dens_vol': bid_dens_vol,
            'ask_dens_price': ask_dens_price,
            'ask_dens_vol': ask_dens_vol,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        chart_df = tdata.get('chart')
        fg_df = tdata.get('fg')
        tapes = tdata.get('tapes', {})
        tape_df = tapes.get(self.symbol)

        tape_info = self._analyze_tape(tape_df)
        density_thr = max(self.min_density_lots, tape_info['avg_vol'] * self.density_mult)
        glass_info = self._find_densities(fg_df, density_thr)

        if not glass_info or not self.price_step:
            return {'state': 'idle', 'levels': {}, 'fg': fg_df, 'tape_info': tape_info}

        step = self.price_step
        bbid = glass_info['best_bid']
        bask = glass_info['best_ask']
        ebid = glass_info['eff_bid']
        eask = glass_info['eff_ask']

        spred_steps = round((eask - ebid) / step)
        spred_pct = ((eask - ebid) / ebid) * 100.0

        chart_calm = self._is_chart_calm(chart_df)
        can_enter = (
            spred_steps >= self.min_spred_steps
            and spred_pct >= self.min_spred_pct
            and chart_calm
            and tape_info['ok']
        )

        buy_level = None
        if glass_info['bid_dens_price'] is not None:
            buy_level = self._round_price(min(glass_info['bid_dens_price'] + step, ebid))

        sell_level = None
        if glass_info['ask_dens_price'] is not None:
            sell_level = self._round_price(max(glass_info['ask_dens_price'] - step, eask))

        return {
            'state': 'active',
            'can_enter': can_enter,
            'spred_steps': spred_steps,
            'best_bid': bbid,
            'best_ask': bask,
            'eff_bid': ebid,
            'eff_ask': eask,
            'bid_dens_price': glass_info['bid_dens_price'],
            'ask_dens_price': glass_info['ask_dens_price'],
            'fg': fg_df,
            'tape_info': tape_info,
            'levels': {
                'buy_level': buy_level,
                'sell_level': sell_level,
            },
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            self.long_support_price = None
            self.short_support_price = None
            self._edge_exit_active = False
            self._last_pos_units = pos_units
            return None

        levels = pdata['levels']
        buy_lvl = levels.get('buy_level')
        sell_lvl = levels.get('sell_level')
        ebid = pdata['eff_bid']
        eask = pdata['eff_ask']
        spred_steps = pdata['spred_steps']
        step = self.price_step or 0.01
        fg_df = pdata.get('fg')
        tape_info = pdata.get('tape_info', {})

        # Фиксируем опорную плотность один раз в момент появления позиции
        if pos_units > 0 and self._last_pos_units <= 0:
            self.long_support_price = self._pending_long_support or pdata.get('bid_dens_price')
            self.short_support_price = None
            self._edge_exit_active = False
        elif pos_units < 0 and self._last_pos_units >= 0:
            self.short_support_price = self._pending_short_support or pdata.get('ask_dens_price')
            self.long_support_price = None
            self._edge_exit_active = False
        elif pos_units == 0 and self._last_pos_units != 0:
            self.long_support_price = None
            self.short_support_price = None
            self._edge_exit_active = False
        self._last_pos_units = pos_units

        # Гистерезис на выход по сжатию спреда (исключаем дребезг между level и edge)
        if self._edge_exit_active:
            if spred_steps > self.exit_spred_steps + self.exit_hysteresis_steps:
                self._edge_exit_active = False
        else:
            if spred_steps <= self.exit_spred_steps:
                self._edge_exit_active = True

        # === 1. УПРАВЛЕНИЕ ОТКРЫТЫМ ЛОНГОМ (строго лимитками) ===
        if pos_units > 0:
            support_broken = (
                self.long_support_price is not None
                and ebid < self.long_support_price
            )
            if support_broken or self._edge_exit_active:
                self._save_debug_glass_snapshot(fg_df, [('SELL', eask)], 'close_long_edge', pos_units, tape_info)
                return 'close_long'

            if sell_lvl is not None:
                self._save_debug_glass_snapshot(fg_df, [('SELL', sell_lvl)], 'close_long_level', pos_units, tape_info)
                return 'close_long_level'

            # Если встречная плотность временно мигнула, спокойно стоим в эффективном крае
            self._save_debug_glass_snapshot(fg_df, [('SELL', eask)], 'close_long_edge', pos_units, tape_info)
            return 'close_long'

        # === 2. УПРАВЛЕНИЕ ОТКРЫТЫМ ШОРТОМ (строго лимитками) ===
        if pos_units < 0:
            support_broken = (
                self.short_support_price is not None
                and eask > self.short_support_price
            )
            if support_broken or self._edge_exit_active:
                self._save_debug_glass_snapshot(fg_df, [('BUY', ebid)], 'close_short_edge', pos_units, tape_info)
                return 'close_short'

            if buy_lvl is not None:
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'close_short_level', pos_units, tape_info)
                return 'close_short_level'

            self._save_debug_glass_snapshot(fg_df, [('BUY', ebid)], 'close_short_edge', pos_units, tape_info)
            return 'close_short'

        # === 3. ПОЗИЦИИ НЕТ (pos_units == 0) -> ПОИСК ВХОДА ===
        if not pdata.get('can_enter'):
            self._pending_long_support = None
            self._pending_short_support = None
            self._save_debug_glass_snapshot(fg_df, [], 'cancel_all', pos_units, tape_info)
            return 'close_all'

        if self.allow_short == 1:
            if (
                buy_lvl is not None
                and sell_lvl is not None
                and round((sell_lvl - buy_lvl) / step) >= self.min_spred_steps
            ):
                self._pending_long_support = pdata.get('bid_dens_price')
                self._pending_short_support = pdata.get('ask_dens_price')
                self._save_debug_glass_snapshot(
                    fg_df,
                    [('BUY', buy_lvl), ('SELL', sell_lvl)],
                    'spred_all_level',
                    pos_units,
                    tape_info,
                )
                return 'spred_all_level'
            elif buy_lvl is not None:
                self._pending_long_support = pdata.get('bid_dens_price')
                self._pending_short_support = None
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'open_long_level', pos_units, tape_info)
                return 'open_long_level'
            elif sell_lvl is not None:
                self._pending_long_support = None
                self._pending_short_support = pdata.get('ask_dens_price')
                self._save_debug_glass_snapshot(fg_df, [('SELL', sell_lvl)], 'open_short_level', pos_units, tape_info)
                return 'open_short_level'
        else:
            if buy_lvl is not None:
                self._pending_long_support = pdata.get('bid_dens_price')
                self._pending_short_support = None
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'open_long_level', pos_units, tape_info)
                return 'open_long_level'

        self._pending_long_support = None
        self._pending_short_support = None
        self._save_debug_glass_snapshot(fg_df, [], 'cancel_all', pos_units, tape_info)
        return 'close_all'

class LTE6b_GOLLUM(BaseTE):
    """
    Улучшенный охотник за чужими ритмичными алгоритмами по ленте тиков (эволюция LTE5b_SMEAGOL).
    Основные доработки по результатам анализа логов (ASTR, OGKB, SNGSP):
      1) Корректный парсинг направления сделок:
         - текстовые direction/side ('BUY', 'B', 'LONG' -> BUY; 'SELL', 'S', 'SHORT' -> SELL);
         - числовые side (0 / 0.0 -> BUY, 1 / 1.0 -> SELL, как в лентах OGKB и SNGSP).
         При необходимости схему можно переопределить параметром numeric_zero_is_buy (по умолчанию 1).
      2) Поиск именно компактной свежей серии (window_sec) вместо глобального value_counts() по всему
         хвосту ленты, с жёсткими ограничениями на средний интервал (max_mean_dt_sec), максимальную
         дыру между соседними принтами (max_single_gap_sec) и коэффициент вариации (max_dt_cv).
      3) Защита от ложных срабатываний на крупные разовые разбивки/айсберги (max_bot_lot и
         max_bot_lot_mult относительно медианы объёмов ленты).
      4) Безопасная работа с float-лотами без обрезки через astype(int) (округление до 4 знаков).
      5) Игнорирование пустых строк spred и пылевых заявок на краю стакана (min_edge_lots),
         единое округление расчётных цен по шагу цены.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 0,
        tape_len: int = 80,
        min_bot_lot: float = 3.0,
        max_bot_lot: float = 200.0,
        max_bot_lot_mult: float = 10.0,
        min_repeats: int = 4,
        window_sec: float = 30.0,
        max_mean_dt_sec: float = 8.0,
        max_single_gap_sec: float = 15.0,
        max_dt_cv: float = 0.55,
        max_silence_sec: float = 15.0,
        numeric_zero_is_buy: int = 1,
        density_mult: float = 4.0,
        min_density_lots: float = 15.0,
        max_depth_steps: int = 10,
        min_edge_lots: float = 10.0,
        ladder_levels: int = 3,
        ladder_step_mult: int = 2,
        take_steps: int = 3,
        debug_mode: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'full_glass': self.symbol,
            'tapes': [self.symbol],
        }
        self.allow_short = int(allow_short)
        self.tape_len = int(tape_len)
        self.min_bot_lot = float(min_bot_lot)
        self.max_bot_lot = float(max_bot_lot)
        self.max_bot_lot_mult = float(max_bot_lot_mult)
        self.min_repeats = int(min_repeats)
        self.window_sec = float(window_sec)
        self.max_mean_dt_sec = float(max_mean_dt_sec)
        self.max_single_gap_sec = float(max_single_gap_sec)
        self.max_dt_cv = float(max_dt_cv)
        self.max_silence_sec = float(max_silence_sec)
        self.numeric_zero_is_buy = int(numeric_zero_is_buy)
        self.density_mult = float(density_mult)
        self.min_density_lots = float(min_density_lots)
        self.max_depth_steps = int(max_depth_steps)
        self.min_edge_lots = float(min_edge_lots)
        self.ladder_levels = int(ladder_levels)
        self.ladder_step_mult = int(ladder_step_mult)
        self.take_steps = int(take_steps)
        self.debug_mode = int(debug_mode)

        self.active_tactic: Optional[str] = None
        self.entry_support_price: Optional[float] = None
        self.entry_ref_price: Optional[float] = None
        self._last_pos_units: int = 0
        self._pending_tactic: Optional[str] = None
        self._pending_support_price: Optional[float] = None
        self._pending_ref_price: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    @staticmethod
    def _format_lot(lot: float) -> Any:
        if float(lot).is_integer():
            return int(round(lot))
        return round(float(lot), 4)

    def _parse_sides(self, df: pd.DataFrame) -> np.ndarray:
        col = 'direction' if 'direction' in df.columns else ('side' if 'side' in df.columns else None)
        if col is not None:
            raw = df[col]
            raw_str = raw.astype(str).str.strip().str.upper()
            buy_tokens = {'BUY', 'B', 'LONG', 'ASK_HIT'}
            sell_tokens = {'SELL', 'S', 'SHORT', 'BID_HIT'}

            if raw_str.isin(buy_tokens | sell_tokens).any():
                return np.where(raw_str.isin(buy_tokens), 'BUY', 'SELL')

            num = pd.to_numeric(raw, errors='coerce')
            if num.notna().any():
                zero_side = 'BUY' if self.numeric_zero_is_buy == 1 else 'SELL'
                one_side = 'SELL' if self.numeric_zero_is_buy == 1 else 'BUY'
                return np.where(num == 0, zero_side, np.where(num == 1, one_side, 'SELL'))

        diffs = pd.to_numeric(df['price'], errors='coerce').diff().fillna(0.0)
        return np.where(diffs >= 0, 'BUY', 'SELL')

    def _save_debug_bundle(
        self,
        fg_df: pd.DataFrame,
        tape_df: pd.DataFrame,
        my_orders: List[Tuple[str, int, float]],
        tactic: str,
        pos_units: int,
        algo_info: Dict[str, Any],
    ):
        if not self.debug_mode or fg_df is None or fg_df.empty:
            return

        sig = (tactic, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_gollum', self.symbol)
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime('%H%M%S_%f')[:-3]

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, amt, price in my_orders:
            if price is None:
                continue
            tag = f"MY_{side}({amt})"
            mask = (pd.to_numeric(snap['price'], errors='coerce') - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {tag}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0.0
                if 'type_cell' in snap.columns:
                    new_row['type_cell'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                elif 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = tag
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tactic'] = tactic
        snap['meta_pos'] = pos_units
        snap['meta_algo_side'] = algo_info.get('side', 'NONE')
        snap['meta_algo_lot'] = algo_info.get('lot', 0)
        snap['meta_algo_dt'] = round(algo_info.get('mean_dt', 0.0), 2)
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tactic}_glass.csv"), index=False)

        if tape_df is not None and not tape_df.empty:
            tape_df.tail(self.tape_len).to_csv(os.path.join(out_dir, f"{ts}_{tactic}_tape.csv"), index=False)

    def _detect_algo_bot(self, tape_df: pd.DataFrame) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty or len(tape_df) < self.min_repeats:
            return {'found': False, 'avg_vol': 1.0}

        recent = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in recent.columns else 'volume'
        recent['__vol__'] = pd.to_numeric(recent[vol_col], errors='coerce').fillna(0.0).round(4)

        pos_vols = recent.loc[recent['__vol__'] > 0, '__vol__']
        avg_vol = max(float(pos_vols.mean()), 1.0) if not pos_vols.empty else 1.0
        med_vol = max(float(pos_vols.median()), 1.0) if not pos_vols.empty else 1.0
        eff_max_lot = min(self.max_bot_lot, max(self.min_bot_lot, med_vol * self.max_bot_lot_mult))

        recent['__side__'] = self._parse_sides(recent)

        has_time = 'time' in recent.columns
        if has_time:
            recent['__dt__'] = pd.to_datetime(recent['time'], errors='coerce')
            last_tape_time = recent['__dt__'].max()
            if pd.notna(last_tape_time) and self.window_sec > 0:
                cutoff = last_tape_time - pd.Timedelta(seconds=self.window_sec)
                in_window = recent[recent['__dt__'] >= cutoff]
            else:
                in_window = recent
        else:
            last_tape_time = None
            in_window = recent

        if len(in_window) < self.min_repeats:
            return {'found': False, 'avg_vol': avg_vol}

        best_candidate = None
        best_score = (-1, float('-inf'))

        for side in ('BUY', 'SELL'):
            sub = in_window[
                (in_window['__side__'] == side)
                & (in_window['__vol__'] >= self.min_bot_lot)
                & (in_window['__vol__'] <= eff_max_lot)
            ]
            if len(sub) < self.min_repeats:
                continue

            vc = sub['__vol__'].value_counts()
            for cand_lot, cnt in vc.items():
                if cnt < self.min_repeats:
                    continue

                bot_prints = sub[sub['__vol__'] == cand_lot]
                mean_dt = 0.0
                if has_time and bot_prints['__dt__'].notna().all() and pd.notna(last_tape_time):
                    silence = (last_tape_time - bot_prints['__dt__'].iloc[-1]).total_seconds()
                    if silence < 0 or silence > self.max_silence_sec:
                        continue

                    dts = bot_prints['__dt__'].diff().dropna().dt.total_seconds()
                    if len(dts) >= 2:
                        if float(dts.max()) > self.max_single_gap_sec:
                            continue
                        mean_dt = float(dts.mean())
                        if mean_dt > self.max_mean_dt_sec:
                            continue
                        std_dt = float(dts.std(ddof=0))
                        if mean_dt > 0 and (std_dt / mean_dt) > self.max_dt_cv:
                            continue
                else:
                    silence = 0.0

                score = (int(cnt), -float(silence))
                if score > best_score:
                    best_score = score
                    best_candidate = {
                        'found': True,
                        'side': side,
                        'lot': self._format_lot(float(cand_lot)),
                        'repeats': int(cnt),
                        'mean_dt': mean_dt,
                        'avg_vol': avg_vol,
                    }

        return best_candidate if best_candidate else {'found': False, 'avg_vol': avg_vol}

    def _analyze_glass(self, fg_df: pd.DataFrame, density_thr: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        step = self.price_step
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

        bid_dens_price, bid_dens_vol = None, 0.0
        for _, row in bids.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p < eff_bid - self.max_depth_steps * step:
                break
            if v >= density_thr:
                bid_dens_price, bid_dens_vol = self._round_price(p), v
                break

        ask_dens_price, ask_dens_vol = None, 0.0
        for _, row in asks.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p > eff_ask + self.max_depth_steps * step:
                break
            if v >= density_thr:
                ask_dens_price, ask_dens_vol = self._round_price(p), v
                break

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'bid_dens_price': bid_dens_price,
            'bid_dens_vol': bid_dens_vol,
            'ask_dens_price': ask_dens_price,
            'ask_dens_vol': ask_dens_vol,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        tape_df = tdata.get('tapes', {}).get(self.symbol)

        algo_info = self._detect_algo_bot(tape_df)
        density_thr = max(self.min_density_lots, algo_info.get('avg_vol', 1.0) * self.density_mult)
        glass_info = self._analyze_glass(fg_df, density_thr)

        if not glass_info or not self.price_step:
            return {'state': 'idle'}

        return {
            'state': 'active',
            'algo': algo_info,
            'glass': glass_info,
            'fg': fg_df,
            'tape': tape_df,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        algo = pdata['algo']
        glass = pdata['glass']
        fg_df = pdata['fg']
        tape_df = pdata['tape']
        ebid = glass['eff_bid']
        eask = glass['eff_ask']
        step = self.price_step or 0.01

        # Фиксируем выбранную тактику и ориентиры в момент входа в позицию
        if pos_units != 0 and self._last_pos_units == 0:
            self.active_tactic = self._pending_tactic
            self.entry_support_price = self._pending_support_price
            self.entry_ref_price = self._pending_ref_price
        elif pos_units == 0 and self._last_pos_units != 0:
            self.active_tactic = None
            self.entry_support_price = None
            self.entry_ref_price = None
        self._last_pos_units = pos_units

        # ================= 1. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ЛОНГА =================
        if pos_units > 0:
            if self.active_tactic == 'COUNTER_SELL_BOT':
                if self.entry_support_price is not None and ebid < self.entry_support_price:
                    self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, eask)], 'EXIT_LONG_STOP', pos_units, algo)
                    return 'close_long'
                target_sell = self._round_price(glass['ask_dens_price'] - step) if glass['ask_dens_price'] else eask
                target_sell = max(target_sell, eask)
                pdata['levels']['sell_level'] = target_sell
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, target_sell)], 'EXIT_COUNTER_LONG', pos_units, algo)
                return 'close_long_level'
            else:
                if not algo.get('found') or algo.get('side') != 'BUY':
                    self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, eask)], 'EXIT_LADDER_TIMEOUT', pos_units, algo)
                    return 'close_long'
                ref = self.entry_ref_price or ebid
                target_sell = max(eask, self._round_price(ref + self.take_steps * step))
                if glass['ask_dens_price'] is not None:
                    target_sell = min(target_sell, self._round_price(glass['ask_dens_price'] - step))
                    target_sell = max(target_sell, eask)
                pdata['levels']['sell_level'] = target_sell
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, target_sell)], 'FEED_BUY_BOT', pos_units, algo)
                return 'close_long_level'

        # ================= 2. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ШОРТА =================
        if pos_units < 0:
            abs_u = abs(pos_units)
            if self.active_tactic == 'COUNTER_BUY_BOT':
                if self.entry_support_price is not None and eask > self.entry_support_price:
                    self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, ebid)], 'EXIT_SHORT_STOP', pos_units, algo)
                    return 'close_short'
                target_buy = self._round_price(glass['bid_dens_price'] + step) if glass['bid_dens_price'] else ebid
                target_buy = min(target_buy, ebid)
                pdata['levels']['buy_level'] = target_buy
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, target_buy)], 'EXIT_COUNTER_SHORT', pos_units, algo)
                return 'close_short_level'
            else:
                if not algo.get('found') or algo.get('side') != 'SELL':
                    self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, ebid)], 'EXIT_LADDER_TIMEOUT', pos_units, algo)
                    return 'close_short'
                ref = self.entry_ref_price or eask
                target_buy = min(ebid, self._round_price(ref - self.take_steps * step))
                if glass['bid_dens_price'] is not None:
                    target_buy = max(target_buy, self._round_price(glass['bid_dens_price'] + step))
                    target_buy = min(target_buy, ebid)
                pdata['levels']['buy_level'] = target_buy
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, target_buy)], 'FEED_SELL_BOT', pos_units, algo)
                return 'close_short_level'

        # ================= 3. ПОЗИЦИИ НЕТ -> ВЫБОР ТАКТИКИ =================
        if not algo.get('found'):
            self._pending_tactic = None
            self._pending_support_price = None
            self._pending_ref_price = None
            self._save_debug_bundle(fg_df, tape_df, [], 'IDLE_NO_ALGO', 0, algo)
            return 'close_all'

        algo_side = algo['side']

        if algo_side == 'BUY':
            if glass['ask_dens_price'] is not None and self.allow_short == 1:
                sell_lvl = max(self._round_price(glass['ask_dens_price'] - step), eask)
                self._pending_tactic = 'COUNTER_BUY_BOT'
                self._pending_support_price = glass['ask_dens_price']
                self._pending_ref_price = None
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'COUNTER_BUY_BOT', 0, algo)
                return 'open_short_level'

            ladder = [
                ('BUY', 1, self._round_price(ebid - k * self.ladder_step_mult * step))
                for k in range(self.ladder_levels)
            ]
            self._pending_tactic = 'LADDER_WITH_BUY_BOT'
            self._pending_support_price = None
            self._pending_ref_price = ebid
            pdata['levels']['ladder_orders'] = ladder
            self._save_debug_bundle(fg_df, tape_df, ladder, 'LADDER_WITH_BUY_BOT', 0, algo)
            return 'ladder_level'

        if algo_side == 'SELL':
            if glass['bid_dens_price'] is not None:
                buy_lvl = min(self._round_price(glass['bid_dens_price'] + step), ebid)
                self._pending_tactic = 'COUNTER_SELL_BOT'
                self._pending_support_price = glass['bid_dens_price']
                self._pending_ref_price = None
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'COUNTER_SELL_BOT', 0, algo)
                return 'open_long_level'

            if self.allow_short == 1:
                ladder = [
                    ('SELL', 1, self._round_price(eask + k * self.ladder_step_mult * step))
                    for k in range(self.ladder_levels)
                ]
                self._pending_tactic = 'LADDER_WITH_SELL_BOT'
                self._pending_support_price = None
                self._pending_ref_price = eask
                pdata['levels']['ladder_orders'] = ladder
                self._save_debug_bundle(fg_df, tape_df, ladder, 'LADDER_WITH_SELL_BOT', 0, algo)
                return 'ladder_level'

        self._pending_tactic = None
        self._pending_support_price = None
        self._pending_ref_price = None
        self._save_debug_bundle(fg_df, tape_df, [], 'IDLE_FILTERED', 0, algo)
        return 'close_all'


class LTE6c_ANGMAR(BaseTE):
    """
    Улучшенный робот анализа дисбаланса ленты тиков и эффективности продвижения цены
    (Effort vs Result, эволюция LTE5c_NAZGUL).
    Основные доработки по результатам анализа логов (ASTR, SNGSP):
      1) Единый парсер направления сделок (_parse_sides): текстовые direction/side по смыслу,
         числовые side (0 / 0.0 -> BUY, 1 / 1.0 -> SELL, с флагом numeric_zero_is_buy=1).
      2) Ограничение основного и короткого окон ленты по времени (main_window_sec и exit_window_sec)
         поверх лимита тиков (tape_len), чтобы пролив 9-20-минутной давности не отравлял сигнал.
      3) Устойчивый расчёт сдвига цены move_steps: сравнение VWAP (или медианы) последней трети
         основного окна с первой третью вместо одиночных крайних тиков по 1-2 лота.
      4) Проверка согласованности при входе в eff_mode=0: не выставлять заявку, если свежий
         дисбаланс imb_exit уже ниже порога выхода exit_imbalance (исключаем мгновенный выход
         по EXHAUST сразу после исполнения).
      5) Игнорирование пустых строк spred и пылевых заявок на краю стакана (min_edge_lots),
         фиксация опорной цены входа entry_price_ref и округление расчётных цен по шагу цены.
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
        min_main_trades: int = 10,
        min_imbalance: float = 0.65,
        exit_imbalance: float = 0.20,
        min_move_steps: int = 3,
        entry_step_mult: int = 2,
        min_density_lots: float = 20.0,
        density_mult: float = 4.0,
        max_depth_steps: int = 12,
        min_edge_lots: float = 10.0,
        stop_steps: int = 8,
        numeric_zero_is_buy: int = 1,
        debug_mode: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'full_glass': self.symbol,
            'tapes': [self.symbol],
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
        self.min_move_steps = int(min_move_steps)
        self.entry_step_mult = int(entry_step_mult)
        self.min_density_lots = float(min_density_lots)
        self.density_mult = float(density_mult)
        self.max_depth_steps = int(max_depth_steps)
        self.min_edge_lots = float(min_edge_lots)
        self.stop_steps = int(stop_steps)
        self.numeric_zero_is_buy = int(numeric_zero_is_buy)
        self.debug_mode = int(debug_mode)

        self.entry_price_ref: Optional[float] = None
        self._pending_entry_ref: Optional[float] = None
        self._last_pos_units: int = 0
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _parse_sides(self, df: pd.DataFrame) -> np.ndarray:
        col = 'direction' if 'direction' in df.columns else ('side' if 'side' in df.columns else None)
        if col is not None:
            raw = df[col]
            raw_str = raw.astype(str).str.strip().str.upper()
            buy_tokens = {'BUY', 'B', 'LONG', 'ASK_HIT'}
            sell_tokens = {'SELL', 'S', 'SHORT', 'BID_HIT'}

            if raw_str.isin(buy_tokens | sell_tokens).any():
                return np.where(raw_str.isin(buy_tokens), 'BUY', 'SELL')

            num = pd.to_numeric(raw, errors='coerce')
            if num.notna().any():
                zero_side = 'BUY' if self.numeric_zero_is_buy == 1 else 'SELL'
                one_side = 'SELL' if self.numeric_zero_is_buy == 1 else 'BUY'
                return np.where(num == 0, zero_side, np.where(num == 1, one_side, 'SELL'))

        diffs = pd.to_numeric(df['price'], errors='coerce').diff().fillna(0.0)
        return np.where(diffs >= 0, 'BUY', 'SELL')

    @staticmethod
    def _vwap(prices: np.ndarray, vols: np.ndarray) -> float:
        tot = float(np.sum(vols))
        if tot > 0:
            return float(np.sum(prices * vols) / tot)
        return float(np.median(prices))

    def _save_debug_bundle(
        self,
        fg_df: pd.DataFrame,
        tape_df: pd.DataFrame,
        my_orders: List[Tuple[str, int, float]],
        tag: str,
        pos_units: int,
        tape_stats: Dict[str, Any],
    ):
        if not self.debug_mode or fg_df is None or fg_df.empty:
            return

        sig = (tag, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_angmar', self.symbol)
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime('%H%M%S_%f')[:-3]

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, amt, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}({amt})"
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
        snap['meta_imb_main'] = round(tape_stats.get('imb_main', 0.0), 3)
        snap['meta_imb_exit'] = round(tape_stats.get('imb_exit', 0.0), 3)
        snap['meta_move_steps'] = round(tape_stats.get('move_steps', 0.0), 1)
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_glass.csv"), index=False)

        if tape_df is not None and not tape_df.empty:
            tape_df.tail(self.tape_len).to_csv(os.path.join(out_dir, f"{ts}_{tag}_tape.csv"), index=False)

    def _calc_tape_stats(self, tape_df: pd.DataFrame) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty or len(tape_df) < self.min_main_trades or not self.price_step:
            return {'ok': False}

        df_t = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in df_t.columns else 'volume'
        df_t['__vol__'] = pd.to_numeric(df_t[vol_col], errors='coerce').fillna(0.0)
        df_t['__price__'] = pd.to_numeric(df_t['price'], errors='coerce')
        df_t = df_t.dropna(subset=['__price__'])
        df_t = df_t[df_t['__vol__'] > 0]
        if len(df_t) < self.min_main_trades:
            return {'ok': False}

        df_t['__side__'] = self._parse_sides(df_t)

        has_time = 'time' in df_t.columns
        if has_time:
            df_t['__dt__'] = pd.to_datetime(df_t['time'], errors='coerce')
            last_time = df_t['__dt__'].max()
            if pd.notna(last_time) and self.main_window_sec > 0:
                main_df = df_t[df_t['__dt__'] >= (last_time - pd.Timedelta(seconds=self.main_window_sec))]
            else:
                main_df = df_t
            if pd.notna(last_time) and self.exit_window_sec > 0:
                exit_df = main_df[main_df['__dt__'] >= (last_time - pd.Timedelta(seconds=self.exit_window_sec))]
            else:
                exit_df = main_df.tail(self.exit_tape_len)
        else:
            main_df = df_t
            exit_df = main_df.tail(self.exit_tape_len)

        if len(main_df) < self.min_main_trades:
            return {'ok': False}

        vols = main_df['__vol__'].to_numpy(dtype=float)
        prices = main_df['__price__'].to_numpy(dtype=float)
        is_buy = (main_df['__side__'] == 'BUY').to_numpy()
        signed_vols = np.where(is_buy, vols, -vols)

        total_vol = float(np.sum(vols))
        if total_vol <= 0:
            return {'ok': False}

        imb_main = float(np.sum(signed_vols) / total_vol)
        avg_vol = max(float(np.mean(vols)), 1.0)

        seg = max(2, len(prices) // 3)
        start_px = self._vwap(prices[:seg], vols[:seg])
        end_px = self._vwap(prices[-seg:], vols[-seg:])
        move_steps = float((end_px - start_px) / self.price_step)

        exit_slice = exit_df.tail(self.exit_tape_len)
        if exit_slice.empty:
            exit_slice = main_df.tail(min(self.exit_tape_len, len(main_df)))
        e_vols = exit_slice['__vol__'].to_numpy(dtype=float)
        e_buy = (exit_slice['__side__'] == 'BUY').to_numpy()
        e_tot = float(np.sum(e_vols))
        imb_exit = float(np.sum(np.where(e_buy, e_vols, -e_vols)) / e_tot) if e_tot > 0 else 0.0

        return {
            'ok': True,
            'imb_main': imb_main,
            'imb_exit': imb_exit,
            'move_steps': move_steps,
            'avg_vol': avg_vol,
        }

    def _find_glass_levels(self, fg_df: pd.DataFrame, density_thr: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        df = fg_df.copy()
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0.0)
        df = df.dropna(subset=['price'])

        step = self.price_step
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

        bid_dens = None
        for _, row in bids.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p < eff_bid - self.max_depth_steps * step:
                break
            if v >= density_thr:
                bid_dens = self._round_price(p)
                break

        ask_dens = None
        for _, row in asks.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p > eff_ask + self.max_depth_steps * step:
                break
            if v >= density_thr:
                ask_dens = self._round_price(p)
                break

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'bid_dens': bid_dens,
            'ask_dens': ask_dens,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        tape_df = tdata.get('tapes', {}).get(self.symbol)
        stats = self._calc_tape_stats(tape_df)

        if not stats.get('ok'):
            return {'state': 'idle'}

        density_thr = max(self.min_density_lots, stats['avg_vol'] * self.density_mult)
        glass = self._find_glass_levels(fg_df, density_thr)
        if not glass:
            return {'state': 'idle'}

        return {
            'state': 'active',
            'stats': stats,
            'glass': glass,
            'fg': fg_df,
            'tape': tape_df,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        stats = pdata['stats']
        glass = pdata['glass']
        fg_df = pdata['fg']
        tape_df = pdata['tape']

        imb_main = stats['imb_main']
        imb_exit = stats['imb_exit']
        move_steps = stats['move_steps']
        ebid = glass['eff_bid']
        eask = glass['eff_ask']
        step = self.price_step or 0.01

        if pos_units > 0 and self._last_pos_units <= 0:
            self.entry_price_ref = self._pending_entry_ref or ebid
        elif pos_units < 0 and self._last_pos_units >= 0:
            self.entry_price_ref = self._pending_entry_ref or eask
        elif pos_units == 0 and self._last_pos_units != 0:
            self.entry_price_ref = None
        self._last_pos_units = pos_units

        # ================= 1. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ЛОНГА =================
        if pos_units > 0:
            if ebid <= self.entry_price_ref - self.stop_steps * step or imb_exit <= -self.min_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, eask)], 'EXIT_LONG_STOP', pos_units, stats)
                return 'close_long'

            if imb_exit < self.exit_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, eask)], 'EXIT_LONG_EXHAUST', pos_units, stats)
                return 'close_long'

            if glass['ask_dens'] is not None:
                sell_lvl = max(self._round_price(glass['ask_dens'] - step), eask)
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, sell_lvl)], 'HOLD_LONG_DENS', pos_units, stats)
                return 'close_long_level'

            return None

        # ================= 2. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ШОРТА =================
        if pos_units < 0:
            abs_u = abs(pos_units)
            if eask >= self.entry_price_ref + self.stop_steps * step or imb_exit >= self.min_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, ebid)], 'EXIT_SHORT_STOP', pos_units, stats)
                return 'close_short'

            if imb_exit > -self.exit_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, ebid)], 'EXIT_SHORT_EXHAUST', pos_units, stats)
                return 'close_short'

            if glass['bid_dens'] is not None:
                buy_lvl = min(self._round_price(glass['bid_dens'] + step), ebid)
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, buy_lvl)], 'HOLD_SHORT_DENS', pos_units, stats)
                return 'close_short_level'

            return None

        # ================= 3. ПОЗИЦИИ НЕТ -> ПОИСК ДИСБАЛАНСА =================
        if self.eff_mode == 0:
            if (
                imb_main <= -self.min_imbalance
                and imb_exit <= -self.exit_imbalance
                and move_steps <= -self.min_move_steps
                and self.allow_short == 1
            ):
                sell_lvl = self._round_price(eask + self.entry_step_mult * step)
                self._pending_entry_ref = sell_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'STEP_SHORT_FLOW', 0, stats)
                return 'open_short_level'

            if (
                imb_main >= self.min_imbalance
                and imb_exit >= self.exit_imbalance
                and move_steps >= self.min_move_steps
            ):
                buy_lvl = self._round_price(ebid - self.entry_step_mult * step)
                self._pending_entry_ref = buy_lvl
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'STEP_LONG_FLOW', 0, stats)
                return 'open_long_level'
        else:
            if imb_main <= -self.min_imbalance and abs(move_steps) < self.min_move_steps:
                buy_lvl = (
                    min(self._round_price(glass['bid_dens'] + step), ebid)
                    if glass['bid_dens'] is not None
                    else ebid
                )
                self._pending_entry_ref = buy_lvl
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'ABSORB_LONG', 0, stats)
                return 'open_long_level'

            if (
                imb_main >= self.min_imbalance
                and abs(move_steps) < self.min_move_steps
                and self.allow_short == 1
            ):
                sell_lvl = (
                    max(self._round_price(glass['ask_dens'] - step), eask)
                    if glass['ask_dens'] is not None
                    else eask
                )
                self._pending_entry_ref = sell_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'ABSORB_SHORT', 0, stats)
                return 'open_short_level'

        self._pending_entry_ref = None
        self._save_debug_bundle(fg_df, tape_df, [], 'IDLE', 0, stats)
        return 'close_all'

class LTE6d_PENDALF(BaseTE):
    """
    Улучшенный робот торговли отскоков в коридоре между крупными плотностями (плитами)
    в стакане (эволюция LTE5d_GANDALF).
    Основные доработки по результатам анализа логов (APTK, ASTR, OGKB):
      1) Отсев пылевых уровней (min_level_lots) перед расчётом квантиля и абсолютный пол
         (min_wall_lots), чтобы заявки по 1-5 лотов не занижали перцентиль.
      2) Гистерезис удержания уже выбранной плиты (wall_keep_ratio): пока текущая плита
         стоит в рабочей зоне и её объём >= wall_thr * wall_keep_ratio, робот не бросает её
         при мелком колебании квантиля.
      3) Защита от перескока на пограничную ступеньку ближе к спреду (wall_switch_mult):
         перестановка ближе к спреду выполняется только при объёме >= wall_thr * wall_switch_mult.
      4) Фильтр пылевых заявок на краю стакана (min_edge_lots), отсев пустых строк spred,
         контроль min_corridor_pct и единое округление цен по шагу цены.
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

        self._locked_bid_wall: Optional[float] = None
        self._locked_ask_wall: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _save_debug_glass(
        self,
        fg_df: pd.DataFrame,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        walls_info: Dict[str, Any],
    ):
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

    def _is_market_calm(self, chart_df: pd.DataFrame) -> bool:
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

    def _find_walls_by_quantile(self, fg_df: pd.DataFrame) -> Dict[str, Any]:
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
            'wall_thr': wall_thr,
            'bid_wall_price': bid_wall_price,
            'bid_wall_vol': bid_wall_vol,
            'ask_wall_price': ask_wall_price,
            'ask_wall_vol': ask_wall_vol,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        chart_df = tdata.get('chart')
        fg_df = tdata.get('fg')

        walls = self._find_walls_by_quantile(fg_df)
        if not walls or not self.price_step:
            return {'state': 'idle'}

        is_calm = self._is_market_calm(chart_df)
        return {
            'state': 'active',
            'is_calm': is_calm,
            'walls': walls,
            'fg': fg_df,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        walls = pdata['walls']
        fg_df = pdata['fg']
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
                self._save_debug_glass(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_LONG_CORRIDOR', pos_units, walls)
                return 'spred_all_level'
            elif sell_lvl is not None:
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass(fg_df, [('SELL', sell_lvl)], 'POS_LONG_EXIT_WALL', pos_units, walls)
                return 'close_long_level'
            return None

        if pos_units < 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None and corridor_ok:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_SHORT_CORRIDOR', pos_units, walls)
                return 'spred_all_level'
            elif buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_glass(fg_df, [('BUY', buy_lvl)], 'POS_SHORT_EXIT_WALL', pos_units, walls)
                return 'close_short_level'
            return None

        # === 2. ПОЗИЦИИ НЕТ -> ПРОВЕРЯЕМ СПОКОЙСТВИЕ И КОРИДОР ===
        if not is_calm or buy_lvl is None or sell_lvl is None:
            self._save_debug_glass(fg_df, [], 'IDLE_TREND_OR_NO_WALLS', 0, walls)
            return 'close_all'

        if not corridor_ok:
            self._save_debug_glass(fg_df, [], 'IDLE_NARROW_CORRIDOR', 0, walls)
            return 'close_all'

        if self.allow_short == 1:
            pdata['levels']['buy_level'] = buy_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'ENTER_BOTH_WALLS', 0, walls)
            return 'spred_all_level'
        else:
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass(fg_df, [('BUY', buy_lvl)], 'ENTER_BID_WALL', 0, walls)
            return 'open_long_level'

class LTE6e_COMMUNISMGHOST(BaseTE):
    """
    Улучшенный кластерный робот торговли отскоков от проторгованных объёмов
    (эволюция LTE5e_BALROG).
    Основные доработки по результатам анализа логов (APTK, ASTR, OGKB):
      1) Мёртвая зона переворота кластера (flip_buffer_steps): один и тот же уровень
         не перекидывается мгновенно между поддержкой (sup_lvl) и сопротивлением (res_lvl)
         при колебании цены на 1 шаг.
      2) Фиксация уровня входа и минимальная дистанция до встречного тейка
         (min_target_steps): при открытии позиции робот не закрывается тут же об тот же
         самый кластер, от которого заходил.
      3) Устойчивый расчёт порога кластера (min_cluster_vol, сочетание квантиля и медианы,
         ограничение влияния одиночного выброса) плюс гистерезис удержания (keep_ratio).
      4) Фильтр пылевых заявок на краю стакана (min_edge_lots), отсев пустых строк spred
         и единое округление расчётных цен по шагу цены.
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
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'chart': self.symbol,
            'full_glass': self.symbol,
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

        self._locked_sup: Optional[float] = None
        self._locked_res: Optional[float] = None
        self._entry_cluster_price: Optional[float] = None
        self._prev_pos: int = 0
        self._ema_cl_thr: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _save_debug_glass(
        self,
        fg_df: pd.DataFrame,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        cl_info: Dict[str, Any],
    ):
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
        snap['meta_cl_thr'] = round(cl_info.get('cl_thr', 0.0), 1)
        snap['meta_sup_lvl'] = f"{cl_info.get('sup_price')} ({cl_info.get('sup_vol', 0):.0f})"
        snap['meta_res_lvl'] = f"{cl_info.get('res_price')} ({cl_info.get('res_vol', 0):.0f})"

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_{p_str}.csv"), index=False)

    def _extract_cluster_profile(self, tdata: Dict[str, Any], min_p: float, max_p: float) -> pd.DataFrame:
        for key in ('clusters', 'cluster', 'profile', 'volume_profile'):
            raw = tdata.get(key)
            if isinstance(raw, pd.DataFrame) and not raw.empty:
                df = raw.copy()
                p_col = next((c for c in ('price', 'level', 'p') if c in df.columns), None)
                v_col = next((c for c in ('volume', 'amount', 'vol', 'v', 'sum_vol') if c in df.columns), None)
                if p_col and v_col:
                    out = pd.DataFrame({
                        'price': pd.to_numeric(df[p_col], errors='coerce'),
                        'vol': pd.to_numeric(df[v_col], errors='coerce').fillna(0.0),
                    }).dropna(subset=['price'])
                    out = out[(out['price'] >= min_p) & (out['price'] <= max_p) & (out['vol'] > 0)]
                    if not out.empty:
                        return out.groupby('price', as_index=False)['vol'].sum()

        chart_df = tdata.get('chart')
        if isinstance(chart_df, pd.DataFrame) and not chart_df.empty:
            v_col = next((c for c in ('volume', 'vol', 'amount') if c in chart_df.columns), None)
            p_col = next((c for c in ('close', 'price') if c in chart_df.columns), None)
            if v_col and p_col:
                recent = chart_df.tail(120).copy()
                prices = pd.to_numeric(recent[p_col], errors='coerce')
                vols = pd.to_numeric(recent[v_col], errors='coerce').fillna(0.0)
                step = self.price_step or 0.01
                rounded_p = (prices / step).round() * step
                out = pd.DataFrame({'price': rounded_p, 'vol': vols}).dropna(subset=['price'])
                out = out[(out['price'] >= min_p) & (out['price'] <= max_p) & (out['vol'] > 0)]
                if not out.empty:
                    return out.groupby('price', as_index=False)['vol'].sum()

        return pd.DataFrame(columns=['price', 'vol'])

    def _compute_threshold(self, vols: np.ndarray) -> float:
        clean = vols[vols >= self.min_cluster_vol]
        if len(clean) == 0:
            return self.min_cluster_vol
        med = float(np.median(clean))
        q_val = float(np.quantile(clean, self.cluster_quantile))
        capped_q = min(q_val, max(med * self.outlier_cap_mult, self.min_cluster_vol))
        raw_thr = max(self.min_cluster_vol, med * self.median_mult, capped_q)

        if self._ema_cl_thr is None:
            self._ema_cl_thr = raw_thr
        else:
            self._ema_cl_thr = 0.7 * self._ema_cl_thr + 0.3 * raw_thr
        return float(self._ema_cl_thr)

    def _analyze_market(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        step = self.price_step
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

        min_p = eff_bid * (1.0 - self.max_depth_pct / 100.0)
        max_p = eff_ask * (1.0 + self.max_depth_pct / 100.0)
        profile = self._extract_cluster_profile(tdata, min_p, max_p)
        if profile.empty:
            return {}

        cl_thr = self._compute_threshold(profile['vol'].to_numpy(dtype=float))
        keep_thr = cl_thr * self.keep_ratio
        flip_buf = self.flip_buffer_steps * step

        # Поддержка: строго ниже eff_bid (и с буфером от прошлого сопротивления)
        sup_cands = profile[profile['price'] <= eff_bid - step * 0.5].sort_values('price', ascending=False)
        if self._locked_res is not None:
            sup_cands = sup_cands[
                (sup_cands['price'] - self._locked_res).abs() >= flip_buf - step * 0.1
            ]

        sup_price: Optional[float] = None
        sup_vol: float = 0.0
        if self._locked_sup is not None:
            m = sup_cands[(sup_cands['price'] - self._locked_sup).abs() < step * 0.25]
            if not m.empty and float(m['vol'].iloc[0]) >= keep_thr:
                sup_price = self._round_price(float(m['price'].iloc[0]))
                sup_vol = float(m['vol'].iloc[0])
        if sup_price is None:
            strong = sup_cands[sup_cands['vol'] >= cl_thr]
            if not strong.empty:
                sup_price = self._round_price(float(strong['price'].iloc[0]))
                sup_vol = float(strong['vol'].iloc[0])

        # Сопротивление: строго выше eff_ask (и с буфером от прошлой поддержки)
        res_cands = profile[profile['price'] >= eff_ask + step * 0.5].sort_values('price', ascending=True)
        if self._locked_sup is not None:
            res_cands = res_cands[
                (res_cands['price'] - self._locked_sup).abs() >= flip_buf - step * 0.1
            ]

        res_price: Optional[float] = None
        res_vol: float = 0.0
        if self._locked_res is not None:
            m = res_cands[(res_cands['price'] - self._locked_res).abs() < step * 0.25]
            if not m.empty and float(m['vol'].iloc[0]) >= keep_thr:
                res_price = self._round_price(float(m['price'].iloc[0]))
                res_vol = float(m['vol'].iloc[0])
        if res_price is None:
            strong = res_cands[res_cands['vol'] >= cl_thr]
            if not strong.empty:
                res_price = self._round_price(float(strong['price'].iloc[0]))
                res_vol = float(strong['vol'].iloc[0])

        self._locked_sup = sup_price
        self._locked_res = res_price

        return {
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'eff_bid': self._round_price(eff_bid),
            'eff_ask': self._round_price(eff_ask),
            'cl_thr': cl_thr,
            'sup_price': sup_price,
            'sup_vol': sup_vol,
            'res_price': res_price,
            'res_vol': res_vol,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        cl_info = self._analyze_market(tdata)
        if not cl_info or not self.price_step:
            return {'state': 'idle'}

        return {
            'state': 'active',
            'cl': cl_info,
            'fg': fg_df,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        cl = pdata['cl']
        fg_df = pdata['fg']
        step = self.price_step or 0.01
        ebid = cl['eff_bid']
        eask = cl['eff_ask']
        sup_p = cl['sup_price']
        res_p = cl['res_price']

        if pos_units == 0:
            self._entry_cluster_price = None
        elif self._prev_pos == 0:
            self._entry_cluster_price = sup_p if pos_units > 0 else res_p
        self._prev_pos = pos_units

        min_target_dist = self.min_target_steps * step

        # === 1. СОПРОВОЖДЕНИЕ ЛОНГА ===
        if pos_units > 0:
            if res_p is not None:
                if self._entry_cluster_price is None or (res_p - self._entry_cluster_price) >= min_target_dist - step * 0.1:
                    sell_lvl = max(self._round_price(res_p - step), eask)
                    pdata['levels']['sell_level'] = sell_lvl
                    self._save_debug_glass(fg_df, [('SELL', sell_lvl)], 'POS_LONG_EXIT_CL', pos_units, cl)
                    return 'close_long_level'
            if self._entry_cluster_price is not None and ebid < self._entry_cluster_price - self.flip_buffer_steps * step:
                self._save_debug_glass(fg_df, [('SELL', eask)], 'POS_LONG_STOP_CL', pos_units, cl)
                return 'close_long'
            return None

        # === 2. СОПРОВОЖДЕНИЕ ШОРТА ===
        if pos_units < 0:
            if sup_p is not None:
                if self._entry_cluster_price is None or (self._entry_cluster_price - sup_p) >= min_target_dist - step * 0.1:
                    buy_lvl = min(self._round_price(sup_p + step), ebid)
                    pdata['levels']['buy_level'] = buy_lvl
                    self._save_debug_glass(fg_df, [('BUY', buy_lvl)], 'POS_SHORT_EXIT_CL', pos_units, cl)
                    return 'close_short_level'
            if self._entry_cluster_price is not None and eask > self._entry_cluster_price + self.flip_buffer_steps * step:
                self._save_debug_glass(fg_df, [('BUY', ebid)], 'POS_SHORT_STOP_CL', pos_units, cl)
                return 'close_short'
            return None

        # === 3. ПОЗИЦИИ НЕТ -> ВХОД ОТ КЛАСТЕРА ===
        buy_lvl = min(self._round_price(sup_p + step), ebid) if sup_p is not None else None
        sell_lvl = (
            max(self._round_price(res_p - step), eask)
            if (self.allow_short == 1 and res_p is not None)
            else None
        )

        if buy_lvl is not None and sell_lvl is not None and (sell_lvl - buy_lvl) >= min_target_dist:
            pdata['levels']['buy_level'] = buy_lvl
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'ENTER_BOTH_CL', 0, cl)
            return 'spred_all_level'

        if buy_lvl is not None:
            pdata['levels']['buy_level'] = buy_lvl
            self._save_debug_glass(fg_df, [('BUY', buy_lvl)], 'ENTER_SUP_CL', 0, cl)
            return 'open_long_level'

        if sell_lvl is not None:
            pdata['levels']['sell_level'] = sell_lvl
            self._save_debug_glass(fg_df, [('SELL', sell_lvl)], 'ENTER_RES_CL', 0, cl)
            return 'open_short_level'

        self._save_debug_glass(fg_df, [], 'IDLE_NO_CLUSTER', 0, cl)
        return 'close_all'
