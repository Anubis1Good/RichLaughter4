import os
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from strategies.BaseTE import BaseTE


class LTE5a_MORIA(BaseTE):
    """
    Сборщик спреда от локальных плотностей в стакане с фильтрацией по ленте тиков и графику.
    Параметры:
      stop=None, take=None,
      allow_short=0,         # 0 - только от лонга (buy -> sell), 1 - в обе стороны
      min_spred_steps=4,     # минимальный спред в шагах цены для входа
      min_spred_pct=0.12,    # минимальный спред в % (чтобы с запасом бить комиссию)
      max_bar_pct=0.60,      # максимальный средний размер свечи (high-low) в % (фильтр спокойного графика)
      bar_window=12,         # окно свечей для оценки спокойствия графика
      tape_len=40,           # сколько последних сделок ленты анализируем
      min_side_ratio=0.25,   # минимальная доля каждой стороны в ленте (0.25 -> баланс 25%/75%)
      density_mult=4.0,      # во сколько раз плотность должна превышать средний тик ленты
      min_density_lots=15,   # минимальный абсолютный размер локальной плотности в лотах
      max_depth_steps=10,    # максимальная глубина поиска плотности от лучшего бида/аска (в шагах)
      exit_spred_steps=2,    # если спред схлопнулся <= этого значения при открытой позе -> жмёмся в край на выход
      debug_glass=0,         # 1 - сохранять снимок стакана с нашей виртуальной заявкой при каждой перестановке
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
        self.debug_glass = int(debug_glass)

        self.entry_support_price: Optional[float] = None
        self._last_debug_state: Optional[tuple] = None

    def _save_debug_glass_snapshot(
        self,
        fg_df: pd.DataFrame,
        my_orders: list,
        action_label: str,
        pos_units: int,
        tape_info: Dict[str, Any],
    ):
        """
        Сохраняет снимок стакана в CSV при каждой новой постановке или перестановке нашей заявки.
        Вклеивает нашу виртуальную заявку в таблицу стакана для наглядного просмотра.
        """
        if not self.debug_glass or fg_df is None or fg_df.empty:
            return

        state_key = (action_label, tuple(my_orders), pos_units)
        if state_key == self._last_debug_state:
            return
        self._last_debug_state = state_key

        out_dir = os.path.join('_logs', 'debug_spread_glass', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            tag = f"MY_{side}"
            mask = (snap['price'] - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {tag}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0
                if 'type' in snap.columns:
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

        fg_df = fg_df.copy()
        fg_df['price'] = pd.to_numeric(fg_df['price'], errors='coerce')
        fg_df['amount'] = pd.to_numeric(fg_df['amount'], errors='coerce').fillna(0.0)
        fg_df = fg_df.dropna(subset=['price'])

        step = self.price_step
        if 'type_cell' in fg_df.columns:
            asks = fg_df[fg_df['type_cell'].isin(['ask', 'bask'])].sort_values('price', ascending=True)
            bids = fg_df[fg_df['type_cell'].isin(['bid', 'bbid'])].sort_values('price', ascending=False)
        else:
            mid_idx = len(fg_df) // 2
            asks = fg_df.iloc[:mid_idx].sort_values('price', ascending=True)
            bids = fg_df.iloc[mid_idx:].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        bid_dens_price, bid_dens_vol = None, 0.0
        max_bid_depth = best_bid - self.max_depth_steps * step
        for _, row in bids.iterrows():
            p = float(row['price'])
            v = float(row['amount'])
            if p < max_bid_depth:
                break
            if v >= density_thr:
                bid_dens_price = p
                bid_dens_vol = v
                break

        ask_dens_price, ask_dens_vol = None, 0.0
        max_ask_depth = best_ask + self.max_depth_steps * step
        for _, row in asks.iterrows():
            p = float(row['price'])
            v = float(row['amount'])
            if p > max_ask_depth:
                break
            if v >= density_thr:
                ask_dens_price = p
                ask_dens_vol = v
                break

        return {
            'best_bid': best_bid,
            'best_ask': best_ask,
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
        spred_steps = round((bask - bbid) / step)
        spred_pct = ((bask - bbid) / bbid) * 100.0

        chart_calm = self._is_chart_calm(chart_df)
        can_enter = (
            spred_steps >= self.min_spred_steps
            and spred_pct >= self.min_spred_pct
            and chart_calm
            and tape_info['ok']
        )

        buy_level = None
        if glass_info['bid_dens_price'] is not None:
            buy_level = min(glass_info['bid_dens_price'] + step, bbid)

        sell_level = None
        if glass_info['ask_dens_price'] is not None:
            sell_level = max(glass_info['ask_dens_price'] - step, bask)

        return {
            'state': 'active',
            'can_enter': can_enter,
            'spred_steps': spred_steps,
            'best_bid': bbid,
            'best_ask': bask,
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
            self.entry_support_price = None
            return None

        levels = pdata['levels']
        buy_lvl = levels.get('buy_level')
        sell_lvl = levels.get('sell_level')
        bbid = pdata['best_bid']
        bask = pdata['best_ask']
        spred_steps = pdata['spred_steps']
        step = self.price_step or 0.01
        fg_df = pdata.get('fg')
        tape_info = pdata.get('tape_info', {})

        # === 1. УПРАВЛЕНИЕ ОТКРЫТЫМ ЛОНГОМ (строго лимитками!) ===
        if pos_units > 0:
            if (
                (self.entry_support_price is not None and bbid < self.entry_support_price)
                or spred_steps <= self.exit_spred_steps
                or sell_lvl is None
            ):
                self.entry_support_price = None
                self._save_debug_glass_snapshot(fg_df, [('SELL', bask)], 'close_long_edge', pos_units, tape_info)
                return 'close_long'

            self._save_debug_glass_snapshot(fg_df, [('SELL', sell_lvl)], 'close_long_level', pos_units, tape_info)
            return 'close_long_level'

        # === 2. УПРАВЛЕНИЕ ОТКРЫТЫМ ШОРТОМ (строго лимитками!) ===
        if pos_units < 0:
            if (
                (self.entry_support_price is not None and bask > self.entry_support_price)
                or spred_steps <= self.exit_spred_steps
                or buy_lvl is None
            ):
                self.entry_support_price = None
                self._save_debug_glass_snapshot(fg_df, [('BUY', bbid)], 'close_short_edge', pos_units, tape_info)
                return 'close_short'

            self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'close_short_level', pos_units, tape_info)
            return 'close_short_level'

        # === 3. ПОЗИЦИИ НЕТ (pos_units == 0) -> ПОИСК ВХОДА ===
        self.entry_support_price = None
        if not pdata.get('can_enter'):
            self._save_debug_glass_snapshot(fg_df, [], 'cancel_all', pos_units, tape_info)
            return 'close_all'

        if self.allow_short == 1:
            if buy_lvl is not None and sell_lvl is not None and (sell_lvl - buy_lvl) >= self.min_spred_steps * step:
                self.entry_support_price = pdata.get('bid_dens_price')
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'spred_all_level', pos_units, tape_info)
                return 'spred_all_level'
            elif buy_lvl is not None:
                self.entry_support_price = pdata.get('bid_dens_price')
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'open_long_level', pos_units, tape_info)
                return 'open_long_level'
            elif sell_lvl is not None:
                self.entry_support_price = pdata.get('ask_dens_price')
                self._save_debug_glass_snapshot(fg_df, [('SELL', sell_lvl)], 'open_short_level', pos_units, tape_info)
                return 'open_short_level'
        else:
            if buy_lvl is not None:
                self.entry_support_price = pdata.get('bid_dens_price')
                self._save_debug_glass_snapshot(fg_df, [('BUY', buy_lvl)], 'open_long_level', pos_units, tape_info)
                return 'open_long_level'

        self._save_debug_glass_snapshot(fg_df, [], 'cancel_all', pos_units, tape_info)
        return 'close_all'

class LTE5b_SMEAGOL(BaseTE):
    """
    Охотник за чужими алгоритмами (покупашами / продавашами) по ленте тиков.
    Самостоятельно выбирает тактику по стакану:
      1) Если на пути алгоритма нет плотности -> ставит лесенку под случайного встречного игрока и раздаёт алгоритму.
      2) Если на пути алгоритма есть плотность -> встаёт контр-заявкой на 1 шаг перед плотностью и забирает откат на паузе.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 0,          # 0 - только в лонг, 1 - в обе стороны
        tape_len: int = 80,            # окно последних сделок для поиска алгоритма
        min_bot_lot: int = 3,          # минимальный лот принта чужого робота (отсекаем шум по 1 лоту)
        min_repeats: int = 4,          # минимальное число одинаковых принтов в серии
        max_dt_cv: float = 0.65,       # макс. коэффициент вариации интервалов времени (ритмичность бота)
        max_silence_sec: float = 12.0, # макс. пауза с последнего принта алгоритма (сек)
        density_mult: float = 4.0,     # во сколько раз плотность больше среднего объёма ленты
        min_density_lots: int = 15,    # мин. размер локальной плотности в лотах
        max_depth_steps: int = 10,     # глубина поиска плотности от лучшего бида/аска (в шагах)
        ladder_levels: int = 3,        # число ступенек лесенки при работе без плотности
        ladder_step_mult: int = 2,     # расстояние между ступеньками лесенки (в шагах цены)
        take_steps: int = 3,           # целевой профит в шагах цены при работе по ходу робота
        debug_mode: int = 0,           # 1 - сохранять стакан с заявками + кусок ленты при перестановке
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'full_glass': self.symbol,
            'tapes': [self.symbol],
        }
        self.allow_short = int(allow_short)
        self.tape_len = int(tape_len)
        self.min_bot_lot = int(min_bot_lot)
        self.min_repeats = int(min_repeats)
        self.max_dt_cv = float(max_dt_cv)
        self.max_silence_sec = float(max_silence_sec)
        self.density_mult = float(density_mult)
        self.min_density_lots = float(min_density_lots)
        self.max_depth_steps = int(max_depth_steps)
        self.ladder_levels = int(ladder_levels)
        self.ladder_step_mult = int(ladder_step_mult)
        self.take_steps = int(take_steps)
        self.debug_mode = int(debug_mode)

        self.active_tactic: Optional[str] = None
        self.entry_support_price: Optional[float] = None
        self.entry_ref_price: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

    def _save_debug_bundle(
        self,
        fg_df: pd.DataFrame,
        tape_df: pd.DataFrame,
        my_orders: List[Tuple[str, int, float]],
        tactic: str,
        pos_units: int,
        algo_info: Dict[str, Any],
    ):
        """Сохраняет пару файлов: снимок стакана с нашими заявками и кусок ленты тиков."""
        if not self.debug_mode or fg_df is None or fg_df.empty:
            return

        sig = (tactic, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_smeagol', self.symbol)
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime('%H%M%S_%f')[:-3]

        # 1. Стакан с вклеенными заявками
        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, amt, price in my_orders:
            if price is None:
                continue
            tag = f"MY_{side}({amt})"
            mask = (snap['price'] - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {tag}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0
                if 'type' in snap.columns:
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

        # 2. Кусок ленты тиков
        if tape_df is not None and not tape_df.empty:
            tape_df.tail(self.tape_len).to_csv(os.path.join(out_dir, f"{ts}_{tactic}_tape.csv"), index=False)

    def _detect_algo_bot(self, tape_df: pd.DataFrame) -> Dict[str, Any]:
        if tape_df is None or tape_df.empty or len(tape_df) < self.min_repeats:
            return {'found': False, 'avg_vol': 1.0}

        recent = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in recent.columns else 'volume'
        recent['__vol__'] = pd.to_numeric(recent[vol_col], errors='coerce').fillna(0).astype(int)
        avg_vol = max(float(recent['__vol__'].mean()), 1.0)

        if 'direction' in recent.columns:
            d_upper = recent['direction'].astype(str).str.upper()
            recent['__side__'] = np.where(d_upper.isin(['BUY', '1', 'B', 'LONG']), 'BUY', 'SELL')
        elif 'side' in recent.columns:
            s_upper = recent['side'].astype(str).str.upper()
            recent['__side__'] = np.where(s_upper.isin(['BUY', '1', 'B', 'LONG']), 'BUY', 'SELL')
        else:
            diffs = pd.to_numeric(recent['price'], errors='coerce').diff().fillna(0.0)
            recent['__side__'] = np.where(diffs >= 0, 'BUY', 'SELL')

        has_time = 'time' in recent.columns
        if has_time:
            recent['__dt__'] = pd.to_datetime(recent['time'], errors='coerce')
            last_tape_time = recent['__dt__'].max()
        else:
            last_tape_time = None

        best_candidate = None
        best_score = -1

        for side in ('BUY', 'SELL'):
            sub = recent[(recent['__side__'] == side) & (recent['__vol__'] >= self.min_bot_lot)]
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
                    if silence > self.max_silence_sec:
                        continue

                    dts = bot_prints['__dt__'].diff().dropna().dt.total_seconds()
                    if len(dts) >= 2:
                        mean_dt = float(dts.mean())
                        std_dt = float(dts.std())
                        if mean_dt > 0 and (std_dt / mean_dt) > self.max_dt_cv:
                            continue

                if cnt > best_score:
                    best_score = cnt
                    best_candidate = {
                        'found': True,
                        'side': side,
                        'lot': int(cand_lot),
                        'repeats': int(cnt),
                        'mean_dt': mean_dt,
                        'avg_vol': avg_vol,
                    }

        return best_candidate if best_candidate else {'found': False, 'avg_vol': avg_vol}

    def _analyze_glass(self, fg_df: pd.DataFrame, density_thr: float) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        fg_df = fg_df.copy()
        fg_df['price'] = pd.to_numeric(fg_df['price'], errors='coerce')
        fg_df['amount'] = pd.to_numeric(fg_df['amount'], errors='coerce').fillna(0.0)
        fg_df = fg_df.dropna(subset=['price'])

        step = self.price_step
        if 'type_cell' in fg_df.columns:
            asks = fg_df[fg_df['type_cell'].isin(['ask', 'bask'])].sort_values('price', ascending=True)
            bids = fg_df[fg_df['type_cell'].isin(['bid', 'bbid'])].sort_values('price', ascending=False)
        else:
            mid_idx = len(fg_df) // 2
            asks = fg_df.iloc[:mid_idx].sort_values('price', ascending=True)
            bids = fg_df.iloc[mid_idx:].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        bid_dens_price, bid_dens_vol = None, 0.0
        for _, row in bids.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p < best_bid - self.max_depth_steps * step:
                break
            if v >= density_thr:
                bid_dens_price, bid_dens_vol = p, v
                break

        ask_dens_price, ask_dens_vol = None, 0.0
        for _, row in asks.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p > best_ask + self.max_depth_steps * step:
                break
            if v >= density_thr:
                ask_dens_price, ask_dens_vol = p, v
                break

        return {
            'best_bid': best_bid,
            'best_ask': best_ask,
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
        bbid = glass['best_bid']
        bask = glass['best_ask']
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0

        # ================= 1. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ЛОНГА =================
        if pos_units > 0:
            # А) Если работали контр-лонг от нижней плотности (против продаваша)
            if self.active_tactic == 'COUNTER_SELL_BOT':
                # Плотность проели -> жмёмся на выход в край стакана (bestAsk)
                if self.entry_support_price is not None and bbid < self.entry_support_price:
                    self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, bask)], 'EXIT_LONG_STOP', pos_units, algo)
                    return 'close_long'
                target_sell = round(glass['ask_dens_price'] - step, decimals) if glass['ask_dens_price'] else bask
                target_sell = max(target_sell, bask)
                pdata['levels']['sell_level'] = target_sell
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, target_sell)], 'EXIT_COUNTER_LONG', pos_units, algo)
                return 'close_long_level'

            # Б) Если набрали лесенкой под покупаша -> подставляем продажу прямо покупашу в стакан
            else:
                if not algo.get('found') or algo.get('side') != 'BUY':
                    # Покупаш выключился -> выходим лимиткой по лучшей цене bestAsk
                    self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, bask)], 'EXIT_LADDER_TIMEOUT', pos_units, algo)
                    return 'close_long'
                ref = self.entry_ref_price or bbid
                target_sell = max(bask, round(ref + self.take_steps * step, decimals))
                if glass['ask_dens_price'] is not None:
                    target_sell = min(target_sell, round(glass['ask_dens_price'] - step, decimals))
                    target_sell = max(target_sell, bask)
                pdata['levels']['sell_level'] = target_sell
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, target_sell)], 'FEED_BUY_BOT', pos_units, algo)
                return 'close_long_level'

        # ================= 2. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ШОРТА =================
        if pos_units < 0:
            abs_u = abs(pos_units)
            if self.active_tactic == 'COUNTER_BUY_BOT':
                if self.entry_support_price is not None and bask > self.entry_support_price:
                    self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, bbid)], 'EXIT_SHORT_STOP', pos_units, algo)
                    return 'close_short'
                target_buy = round(glass['bid_dens_price'] + step, decimals) if glass['bid_dens_price'] else bbid
                target_buy = min(target_buy, bbid)
                pdata['levels']['buy_level'] = target_buy
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, target_buy)], 'EXIT_COUNTER_SHORT', pos_units, algo)
                return 'close_short_level'
            else:
                if not algo.get('found') or algo.get('side') != 'SELL':
                    self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, bbid)], 'EXIT_LADDER_TIMEOUT', pos_units, algo)
                    return 'close_short'
                ref = self.entry_ref_price or bask
                target_buy = min(bbid, round(ref - self.take_steps * step, decimals))
                if glass['bid_dens_price'] is not None:
                    target_buy = max(target_buy, round(glass['bid_dens_price'] + step, decimals))
                    target_buy = min(target_buy, bbid)
                pdata['levels']['buy_level'] = target_buy
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, target_buy)], 'FEED_SELL_BOT', pos_units, algo)
                return 'close_short_level'

        # ================= 3. ПОЗИЦИИ НЕТ -> САМОСТОЯТЕЛЬНЫЙ ВЫБОР ТАКТИКИ =================
        self.active_tactic = None
        self.entry_support_price = None
        self.entry_ref_price = None

        if not algo.get('found'):
            self._save_debug_bundle(fg_df, tape_df, [], 'IDLE_NO_ALGO', 0, algo)
            return 'close_all'

        algo_side = algo['side']

        # --- В ленте обнаружен ПОКУПАШ (BUY) ---
        if algo_side == 'BUY':
            # Вариант 1: На пути покупаша есть плотность сверху И разрешён шорт -> контр-работа от плотности
            if glass['ask_dens_price'] is not None and self.allow_short == 1:
                sell_lvl = max(round(glass['ask_dens_price'] - step, decimals), bask)
                self.active_tactic = 'COUNTER_BUY_BOT'
                self.entry_support_price = glass['ask_dens_price']
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'COUNTER_BUY_BOT', 0, algo)
                return 'open_short_level'

            # Вариант 2: Плотности сверху нет (или шорт выключен) -> ставим проп-лесенку на подбор под случайного продавца
            ladder = [
                ('BUY', 1, round(bbid - k * self.ladder_step_mult * step, decimals))
                for k in range(self.ladder_levels)
            ]
            self.active_tactic = 'LADDER_WITH_BUY_BOT'
            self.entry_ref_price = bbid
            pdata['levels']['ladder_orders'] = ladder
            self._save_debug_bundle(fg_df, tape_df, ladder, 'LADDER_WITH_BUY_BOT', 0, algo)
            return 'ladder_level'

        # --- В ленте обнаружен ПРОДАВАШ (SELL) ---
        if algo_side == 'SELL':
            # Вариант 1: Снизу есть плотность -> контр-покупка от нижней плотности (работает даже при allow_short=0)
            if glass['bid_dens_price'] is not None:
                buy_lvl = min(round(glass['bid_dens_price'] + step, decimals), bbid)
                self.active_tactic = 'COUNTER_SELL_BOT'
                self.entry_support_price = glass['bid_dens_price']
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'COUNTER_SELL_BOT', 0, algo)
                return 'open_long_level'

            # Вариант 2: Плотности снизу нет и разрешён шорт -> проп-лесенка на продажу под случайного покупателя
            if self.allow_short == 1:
                ladder = [
                    ('SELL', 1, round(bask + k * self.ladder_step_mult * step, decimals))
                    for k in range(self.ladder_levels)
                ]
                self.active_tactic = 'LADDER_WITH_SELL_BOT'
                self.entry_ref_price = bask
                pdata['levels']['ladder_orders'] = ladder
                self._save_debug_bundle(fg_df, tape_df, ladder, 'LADDER_WITH_SELL_BOT', 0, algo)
                return 'ladder_level'

        self._save_debug_bundle(fg_df, tape_df, [], 'IDLE_FILTERED', 0, algo)
        return 'close_all'

class LTE5c_NAZGUL(BaseTE):
    """
    Робот анализа дисбаланса ленты тиков и эффективности продвижения цены (Effort vs Result).
    - eff_mode=0: По ходу успешного продавливания стакана, но вход с отступом (step) на случайном откате.
    - eff_mode=1: Поглощение дисбаланса (айсберг/стена в стакане) — контртренд от уровня.
    Выход строго лимитками при истощении свежего дисбаланса или перед встречной плотностью.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,          # 1 - в обе стороны, 0 - только лонг
        eff_mode: int = 0,             # 0 - по ходу продавливания с отступом, 1 - контр-поглощение
        tape_len: int = 60,            # основное окно ленты для оценки дисбаланса
        exit_tape_len: int = 20,       # короткое окно свежих тиков для фиксации истощения потока
        min_imbalance: float = 0.65,   # порог дисбаланса для входа (0.65 -> >82% объёма в одну сторону)
        exit_imbalance: float = 0.20,  # порог свежего дисбаланса для выхода (поток выдохся)
        min_move_steps: int = 3,       # мин. сдвиг цены в шагах для подтверждения продавливания
        entry_step_mult: int = 2,      # отступ в шагах выше/ниже спреда для поимки случайного отката
        min_density_lots: int = 20,    # мин. размер плотности в стакане для постановки тейка
        density_mult: float = 4.0,     # множитель среднего тика для определения плотности
        max_depth_steps: int = 12,     # глубина поиска плотности тейка в шагах
        stop_steps: int = 8,           # защитный стоп в шагах против входа
        debug_mode: int = 0,           # 1 - сохранять стакан + кусок ленты при смене заявок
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
        self.min_imbalance = float(min_imbalance)
        self.exit_imbalance = float(exit_imbalance)
        self.min_move_steps = int(min_move_steps)
        self.entry_step_mult = int(entry_step_mult)
        self.min_density_lots = float(min_density_lots)
        self.density_mult = float(density_mult)
        self.max_depth_steps = int(max_depth_steps)
        self.stop_steps = int(stop_steps)
        self.debug_mode = int(debug_mode)

        self.entry_price_ref: Optional[float] = None
        self._last_debug_sig: Optional[tuple] = None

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

        out_dir = os.path.join('_logs', 'debug_nazgul', self.symbol)
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime('%H%M%S_%f')[:-3]

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, amt, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}({amt})"
            mask = (snap['price'] - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0
                if 'type' in snap.columns:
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
        if tape_df is None or tape_df.empty or len(tape_df) < max(self.tape_len, 15) or not self.price_step:
            return {'ok': False}

        df_t = tape_df.tail(self.tape_len).copy()
        vol_col = 'amount' if 'amount' in df_t.columns else 'volume'
        vols = pd.to_numeric(df_t[vol_col], errors='coerce').fillna(0.0).to_numpy()
        prices = pd.to_numeric(df_t['price'], errors='coerce').fillna(0.0).to_numpy()

        if 'direction' in df_t.columns:
            d_upper = df_t['direction'].astype(str).str.upper()
            is_buy = d_upper.isin(['BUY', '1', 'B', 'LONG']).to_numpy()
        elif 'side' in df_t.columns:
            s_upper = df_t['side'].astype(str).str.upper()
            is_buy = s_upper.isin(['BUY', '1', 'B', 'LONG']).to_numpy()
        else:
            diffs = np.diff(prices, prepend=prices[0])
            is_buy = diffs >= 0

        signed_vols = np.where(is_buy, vols, -vols)
        total_vol = float(np.sum(vols))
        if total_vol <= 0:
            return {'ok': False}

        imb_main = float(np.sum(signed_vols) / total_vol)
        move_steps = float((prices[-1] - prices[0]) / self.price_step)
        avg_vol = max(float(np.mean(vols)), 1.0)

        exit_n = min(self.exit_tape_len, len(vols))
        exit_tot = float(np.sum(vols[-exit_n:]))
        imb_exit = float(np.sum(signed_vols[-exit_n:]) / exit_tot) if exit_tot > 0 else 0.0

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

        fg_df = fg_df.copy()
        fg_df['price'] = pd.to_numeric(fg_df['price'], errors='coerce')
        fg_df['amount'] = pd.to_numeric(fg_df['amount'], errors='coerce').fillna(0.0)
        fg_df = fg_df.dropna(subset=['price'])

        step = self.price_step
        if 'type_cell' in fg_df.columns:
            asks = fg_df[fg_df['type_cell'].isin(['ask', 'bask'])].sort_values('price', ascending=True)
            bids = fg_df[fg_df['type_cell'].isin(['bid', 'bbid'])].sort_values('price', ascending=False)
        else:
            mid_idx = len(fg_df) // 2
            asks = fg_df.iloc[:mid_idx].sort_values('price', ascending=True)
            bids = fg_df.iloc[mid_idx:].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        bid_dens = None
        for _, row in bids.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p < best_bid - self.max_depth_steps * step:
                break
            if v >= density_thr:
                bid_dens = p
                break

        ask_dens = None
        for _, row in asks.iterrows():
            p, v = float(row['price']), float(row['amount'])
            if p > best_ask + self.max_depth_steps * step:
                break
            if v >= density_thr:
                ask_dens = p
                break

        return {
            'best_bid': best_bid,
            'best_ask': best_ask,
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
        bbid = glass['best_bid']
        bask = glass['best_ask']
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0

        # ================= 1. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ЛОНГА =================
        if pos_units > 0:
            if self.entry_price_ref is None:
                self.entry_price_ref = bbid

            # Стоп по уходу цены против входа или развороту свежего потока в продажи
            if bbid <= self.entry_price_ref - self.stop_steps * step or imb_exit <= -self.min_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, bask)], 'EXIT_LONG_STOP', pos_units, stats)
                return 'close_long'

            # Главный выход: свежий дисбаланс покупок выдохся -> ставим лимитку в bestAsk
            if imb_exit < self.exit_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, bask)], 'EXIT_LONG_EXHAUST', pos_units, stats)
                return 'close_long'

            # Пока покупатели ещё давят -> держим тейк перед ближайшей верхней плотностью
            if glass['ask_dens'] is not None:
                sell_lvl = max(round(glass['ask_dens'] - step, decimals), bask)
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', pos_units, sell_lvl)], 'HOLD_LONG_DENS', pos_units, stats)
                return 'close_long_level'

            return None

        # ================= 2. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ШОРТА =================
        if pos_units < 0:
            abs_u = abs(pos_units)
            if self.entry_price_ref is None:
                self.entry_price_ref = bask

            # Стоп по уходу цены вверх или развороту свежего потока в покупки
            if bask >= self.entry_price_ref + self.stop_steps * step or imb_exit >= self.min_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, bbid)], 'EXIT_SHORT_STOP', pos_units, stats)
                return 'close_short'

            # Главный выход: поток продаж выдохся (свежий дисбаланс поднялся выше -exit_imbalance) -> откуп в bestBid
            if imb_exit > -self.exit_imbalance:
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, bbid)], 'EXIT_SHORT_EXHAUST', pos_units, stats)
                return 'close_short'

            # Пока продавцы ещё давят -> держим тейк на 1 шаг перед нижней плотностью
            if glass['bid_dens'] is not None:
                buy_lvl = min(round(glass['bid_dens'] + step, decimals), bbid)
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', abs_u, buy_lvl)], 'HOLD_SHORT_DENS', pos_units, stats)
                return 'close_short_level'

            return None

        # ================= 3. ПОЗИЦИИ НЕТ -> ПОИСК ДИСБАЛАНСА =================
        self.entry_price_ref = None

        # --- Вариант А: По ходу продавливания с отступом (eff_mode == 0) ---
        if self.eff_mode == 0:
            # Сильные продажи реально продавливают стакан вниз -> ставим ШОРТ с отступом выше спреда под случайного покупателя
            if imb_main <= -self.min_imbalance and move_steps <= -self.min_move_steps and self.allow_short == 1:
                sell_lvl = round(bask + self.entry_step_mult * step, decimals)
                self.entry_price_ref = sell_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'STEP_SHORT_FLOW', 0, stats)
                return 'open_short_level'

            # Сильные покупки реально толкают стакан вверх -> ставим ЛОНГ с отступом ниже спреда под случайного продавца
            if imb_main >= self.min_imbalance and move_steps >= self.min_move_steps:
                buy_lvl = round(bbid - self.entry_step_mult * step, decimals)
                self.entry_price_ref = buy_lvl
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'STEP_LONG_FLOW', 0, stats)
                return 'open_long_level'

        # --- Вариант Б: Поглощение дисбаланса стеной / айсбергом (eff_mode == 1) ---
        else:
            # Сильные продажи упёрлись в стену (цена почти не упала) -> контр-ЛОНГ перед нижней плотностью
            if imb_main <= -self.min_imbalance and abs(move_steps) < self.min_move_steps:
                buy_lvl = min(round(glass['bid_dens'] + step, decimals), bbid) if glass['bid_dens'] else bbid
                self.entry_price_ref = buy_lvl
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_bundle(fg_df, tape_df, [('BUY', 1, buy_lvl)], 'ABSORB_LONG', 0, stats)
                return 'open_long_level'

            # Сильные покупки упёрлись в стену сверху -> контр-ШОРТ перед верхней плотностью
            if imb_main >= self.min_imbalance and abs(move_steps) < self.min_move_steps and self.allow_short == 1:
                sell_lvl = max(round(glass['ask_dens'] - step, decimals), bask) if glass['ask_dens'] else bask
                self.entry_price_ref = sell_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_bundle(fg_df, tape_df, [('SELL', 1, sell_lvl)], 'ABSORB_SHORT', 0, stats)
                return 'open_short_level'

        self._save_debug_bundle(fg_df, tape_df, [], 'IDLE', 0, stats)
        return 'close_all'

class LTE5d_GANDALF(BaseTE):
    """
    Робот торговли отскоков в коридоре между крупными плотностями (плитами) в стакане.
    - Плиты определяются автоматически по квантилю объёмов в стакане (wall_quantile).
    - Глубина поиска задаётся в процентах от текущей цены (max_depth_pct).
    - Всегда ставит лимитку на 1 шаг впереди плиты.
    - При наличии позиции выставляет на противоположной плите закрытие + переворот (через spred_all_level)
      или закрытие (при allow_short=0), плюс работают штатные stop/take из BaseTE.
    - Фильтр спокойного боковика по графику (trend_window, max_range_pct, max_er).
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,           # 1 - работаем в обе стороны с переворотом, 0 - только от лонга
        wall_quantile: float = 0.90,    # квантиль объёма в стакане для признания уровня плитой (0.90 = топ 10% объёмов)
        max_depth_pct: float = 2.0,     # глубина поиска плит в процентах в обе стороны от спреда
        min_corridor_pct: float = 0.25, # минимальная ширина коридора между плитами в %
        trend_window: int = 20,         # окно свечей для проверки спокойствия / боковика
        max_range_pct: float = 1.5,     # макс. размах цены за trend_window в % (отсекаем сильные полёты)
        max_er: float = 0.35,           # макс. коэффициент эффективности тренда Кауфмана (0..1, <0.35 = боковик)
        debug_glass: int = 0,           # 1 - сохранять снимок стакана с заявкой при перестановке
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
        self.trend_window = int(trend_window)
        self.max_range_pct = float(max_range_pct)
        self.max_er = float(max_er)
        self.debug_glass = int(debug_glass)

        self._last_debug_sig: Optional[tuple] = None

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

        out_dir = os.path.join('_logs', 'debug_gandalf', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}"
            mask = (snap['price'] - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0
                if 'type' in snap.columns:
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
        """Фильтр спокойного рынка без безоткатного тренда (диапазон + Efficiency Ratio)."""
        if chart_df is None or len(chart_df) < self.trend_window + 1:
            return False

        recent = chart_df.tail(self.trend_window + 1)
        closes = recent['close'].to_numpy(dtype=float)
        highs = recent['high'].to_numpy(dtype=float)
        lows = recent['low'].to_numpy(dtype=float)

        cur_close = closes[-1]
        if cur_close <= 0:
            return False

        # 1. Общий размах окна в процентах
        range_pct = ((np.max(highs[1:]) - np.min(lows[1:])) / cur_close) * 100.0
        if range_pct > self.max_range_pct:
            return False

        # 2. Коэффициент эффективности Кауфмана (направленность движения от 0 до 1)
        net_change = abs(closes[-1] - closes[0])
        sum_steps = float(np.sum(np.abs(np.diff(closes))))
        er = (net_change / sum_steps) if sum_steps > 0 else 0.0

        return er <= self.max_er

    def _find_walls_by_quantile(self, fg_df: pd.DataFrame) -> Dict[str, Any]:
        """Ищет ближайшие крупные плотности в пределах max_depth_pct по квантилю объёмов стакана."""
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        fg_df = fg_df.copy()
        fg_df['price'] = pd.to_numeric(fg_df['price'], errors='coerce')
        fg_df['amount'] = pd.to_numeric(fg_df['amount'], errors='coerce').fillna(0.0)
        fg_df = fg_df.dropna(subset=['price'])

        if 'type_cell' in fg_df.columns:
            asks = fg_df[fg_df['type_cell'].isin(['ask', 'bask'])].sort_values('price', ascending=True)
            bids = fg_df[fg_df['type_cell'].isin(['bid', 'bbid'])].sort_values('price', ascending=False)
        else:
            mid_idx = len(fg_df) // 2
            asks = fg_df.iloc[:mid_idx].sort_values('price', ascending=True)
            bids = fg_df.iloc[mid_idx:].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        min_bid_price = best_bid * (1.0 - self.max_depth_pct / 100.0)
        max_ask_price = best_ask * (1.0 + self.max_depth_pct / 100.0)

        bids_in_zone = bids[bids['price'] >= min_bid_price]
        asks_in_zone = asks[asks['price'] <= max_ask_price]

        zone_vols = pd.concat([bids_in_zone['amount'], asks_in_zone['amount']]).astype(float)
        zone_vols = zone_vols[zone_vols > 0]
        if len(zone_vols) < 4:
            return {}

        wall_thr = float(np.quantile(zone_vols, self.wall_quantile))
        if wall_thr <= 0:
            return {}

        bid_wall_price, bid_wall_vol = None, 0.0
        for _, row in bids_in_zone.iterrows():
            v = float(row['amount'])
            if v >= wall_thr:
                bid_wall_price = float(row['price'])
                bid_wall_vol = v
                break

        ask_wall_price, ask_wall_vol = None, 0.0
        for _, row in asks_in_zone.iterrows():
            v = float(row['amount'])
            if v >= wall_thr:
                ask_wall_price = float(row['price'])
                ask_wall_vol = v
                break

        return {
            'best_bid': best_bid,
            'best_ask': best_ask,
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
        bbid = walls['best_bid']
        bask = walls['best_ask']
        bid_w_p = walls['bid_wall_price']
        ask_w_p = walls['ask_wall_price']

        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0

        # Всегда встаём на 1 шаг впереди найденной плиты (если не пересекает спред)
        buy_lvl = min(round(bid_w_p + step, decimals), bbid) if bid_w_p is not None else None
        sell_lvl = max(round(ask_w_p - step, decimals), bask) if ask_w_p is not None else None

        # === 1. ЕСЛИ УЖЕ ЕСТЬ ПОЗИЦИЯ -> СОПРОВОЖДЕНИЕ НА ПРОТИВОПОЛОЖНОЙ ПЛИТЕ ===
        # (Плюс базовый класс BaseTE параллельно сам контролирует штатные stop и take!)
        if pos_units > 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None:
                # На верхней плите автоматически выставится объём позиции + объём разворота (lot - current_amount)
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
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None:
                # На нижней плите автоматически выставится объём откупа шорта + объём лонга
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_glass(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_SHORT_CORRIDOR', pos_units, walls)
                return 'spred_all_level'
            elif buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_glass(fg_df, [('BUY', buy_lvl)], 'POS_SHORT_EXIT_WALL', pos_units, walls)
                return 'close_short_level'
            return None

        # === 2. ПОЗИЦИИ НЕТ -> ПРОВЕРЯЕМ СПОКОЙСТВИЕ РЫНКА И КОРИДОР МЕЖДУ ПЛИТАМИ ===
        if not is_calm or buy_lvl is None or sell_lvl is None:
            self._save_debug_glass(fg_df, [], 'IDLE_TREND_OR_NO_WALLS', 0, walls)
            return 'close_all'

        corridor_pct = ((ask_w_p - bid_w_p) / bid_w_p) * 100.0
        if corridor_pct < self.min_corridor_pct:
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


class LTE5e_BALROG(BaseTE):
    """
    Кластерный робот торговли отскоков от аномальных узлов объёма (POC / HVN) в кластерах свечей.
    - Ищет самые крупные проторгованные ценовые уровни за последние cluster_bars свечей по квантилю объёма.
    - Встаёт лимиткой на front_steps шагов перед ближайшей кластерной поддержкой / сопротивлением.
    - Закрывается по штатным stop/take из BaseTE либо на противоположном кластерном уровне.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        cluster_tf: int = 15,            # Таймфрейм кластеров в минутах (5, 15, 60 и т.д.; 0 = базовый ТФ)
        cluster_bars: int = 12,
        cluster_quantile: float = 0.95,
        max_dist_pct: float = 2.5,
        min_corridor_pct: float = 0.25,
        front_steps: int = 1,
        debug_mode: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.cluster_tf = int(cluster_tf)
        self.needs_info = {
            'clusters': (self.symbol, self.cluster_tf) if self.cluster_tf > 0 else self.symbol,
            'full_glass': self.symbol,
        }

        self.allow_short = int(allow_short)
        self.cluster_bars = int(cluster_bars)
        self.cluster_quantile = float(cluster_quantile)
        self.max_dist_pct = float(max_dist_pct)
        self.min_corridor_pct = float(min_corridor_pct)
        self.front_steps = int(front_steps)
        self.debug_mode = int(debug_mode)

        self._last_debug_sig: Optional[tuple] = None

    def _save_debug_snapshot(
        self,
        fg_df: pd.DataFrame,
        my_orders: List[Tuple[str, float]],
        tag: str,
        pos_units: int,
        cl_info: Dict[str, Any],
    ):
        if not self.debug_mode or fg_df is None or fg_df.empty:
            return

        sig = (tag, tuple(my_orders), pos_units)
        if sig == self._last_debug_sig:
            return
        self._last_debug_sig = sig

        out_dir = os.path.join('_logs', 'debug_balrog', self.symbol)
        os.makedirs(out_dir, exist_ok=True)

        snap = fg_df.copy()
        snap['my_order'] = ''
        step = self.price_step or 0.01

        for side, price in my_orders:
            if price is None:
                continue
            label = f"MY_{side}"
            mask = (snap['price'] - price).abs() < (step * 0.25)
            if mask.any():
                snap.loc[mask, 'my_order'] = snap.loc[mask, 'my_order'].apply(
                    lambda x: f"{x} | {label}".strip(' |')
                )
            else:
                new_row = {col: np.nan for col in snap.columns}
                new_row['price'] = price
                new_row['amount'] = 0
                if 'type' in snap.columns:
                    new_row['type'] = 'MY_ASK' if side == 'SELL' else 'MY_BID'
                new_row['my_order'] = label
                snap = pd.concat([snap, pd.DataFrame([new_row])], ignore_index=True)

        snap = snap.sort_values('price', ascending=False).reset_index(drop=True)
        snap['meta_tag'] = tag
        snap['meta_pos'] = pos_units
        snap['meta_cl_thr'] = round(cl_info.get('vol_thr', 0.0), 1)
        snap['meta_sup_lvl'] = f"{cl_info.get('sup_price')} ({cl_info.get('sup_vol', 0):.0f})"
        snap['meta_res_lvl'] = f"{cl_info.get('res_price')} ({cl_info.get('res_vol', 0):.0f})"

        ts = datetime.now().strftime('%H%M%S_%f')[:-3]
        p_str = "_".join(f"{s}_{p}" for s, p in my_orders if p is not None) or "NONE"
        snap.to_csv(os.path.join(out_dir, f"{ts}_{tag}_{p_str}.csv"), index=False)

    def _extract_cluster_nodes(self, clusters_raw: Any) -> pd.DataFrame:
        """
        Парсер кластеров из CscalpClient.get_clusters():
        колонки ['ms', 'price', 'amount', 'direction', ...].
        """
        if clusters_raw is None or not isinstance(clusters_raw, pd.DataFrame) or clusters_raw.empty:
            return pd.DataFrame(columns=['price', 'volume'])

        df_c = clusters_raw.copy()
        df_c['price'] = pd.to_numeric(df_c['price'], errors='coerce')
        df_c['amount'] = pd.to_numeric(df_c['amount'], errors='coerce').fillna(0.0)
        df_c = df_c.dropna(subset=['price'])

        if 'ms' in df_c.columns:
            unique_bars = sorted(df_c['ms'].unique())
            if len(unique_bars) < 2:
                return pd.DataFrame(columns=['price', 'volume'])
            target_bars = unique_bars[-(self.cluster_bars + 1):-1]
            df_c = df_c[df_c['ms'].isin(target_bars)]

        df_c = df_c[df_c['amount'] > 0]
        if df_c.empty:
            return pd.DataFrame(columns=['price', 'volume'])

        grouped = df_c.groupby('price', as_index=False)['amount'].sum()
        grouped.columns = ['price', 'volume']
        return grouped

    def _find_cluster_levels(self, clusters_raw: Any, fg_df: pd.DataFrame) -> Dict[str, Any]:
        if fg_df is None or fg_df.empty or not self.price_step:
            return {}

        fg_df = fg_df.copy()
        fg_df['price'] = pd.to_numeric(fg_df['price'], errors='coerce')
        fg_df['amount'] = pd.to_numeric(fg_df['amount'], errors='coerce').fillna(0.0)
        fg_df = fg_df.dropna(subset=['price'])

        if 'type_cell' in fg_df.columns:
            asks = fg_df[fg_df['type_cell'].isin(['ask', 'bask'])].sort_values('price', ascending=True)
            bids = fg_df[fg_df['type_cell'].isin(['bid', 'bbid'])].sort_values('price', ascending=False)
        else:
            mid_idx = len(fg_df) // 2
            asks = fg_df.iloc[:mid_idx].sort_values('price', ascending=True)
            bids = fg_df.iloc[mid_idx:].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {}

        best_ask = float(asks['price'].iloc[0])
        best_bid = float(bids['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {}

        nodes = self._extract_cluster_nodes(clusters_raw)
        if len(nodes) < 4:
            return {}

        vol_thr = float(np.quantile(nodes['volume'], self.cluster_quantile))
        if vol_thr <= 0:
            return {}

        heavy_nodes = nodes[nodes['volume'] >= vol_thr]

        min_price = best_bid * (1.0 - self.max_dist_pct / 100.0)
        max_price = best_ask * (1.0 + self.max_dist_pct / 100.0)

        sup_candidates = heavy_nodes[(heavy_nodes['price'] <= best_bid) & (heavy_nodes['price'] >= min_price)].sort_values('price', ascending=False)
        sup_price = float(sup_candidates['price'].iloc[0]) if not sup_candidates.empty else None
        sup_vol = float(sup_candidates['volume'].iloc[0]) if not sup_candidates.empty else 0.0

        res_candidates = heavy_nodes[(heavy_nodes['price'] >= best_ask) & (heavy_nodes['price'] <= max_price)].sort_values('price', ascending=True)
        res_price = float(res_candidates['price'].iloc[0]) if not res_candidates.empty else None
        res_vol = float(res_candidates['volume'].iloc[0]) if not res_candidates.empty else 0.0

        return {
            'best_bid': best_bid,
            'best_ask': best_ask,
            'vol_thr': vol_thr,
            'sup_price': sup_price,
            'sup_vol': sup_vol,
            'res_price': res_price,
            'res_vol': res_vol,
        }


    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
        clusters_raw = tdata.get('clusters')
        cl_info = self._find_cluster_levels(clusters_raw, fg_df)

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
        bbid = cl['best_bid']
        bask = cl['best_ask']
        sup_p = cl['sup_price']
        res_p = cl['res_price']

        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0

        buy_lvl = min(round(sup_p + self.front_steps * step, decimals), bbid) if sup_p is not None else None
        sell_lvl = max(round(res_p - self.front_steps * step, decimals), bask) if res_p is not None else None

        # === 1. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ЛОНГА ===
        if pos_units > 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_LONG_CLUSTER', pos_units, cl)
                return 'spred_all_level'
            elif sell_lvl is not None:
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_snapshot(fg_df, [('SELL', sell_lvl)], 'POS_LONG_EXIT_CL', pos_units, cl)
                return 'close_long_level'
            return None

        # === 2. СОПРОВОЖДЕНИЕ ОТКРЫТОГО ШОРТА ===
        if pos_units < 0:
            if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'POS_SHORT_CLUSTER', pos_units, cl)
                return 'spred_all_level'
            elif buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl)], 'POS_SHORT_EXIT_CL', pos_units, cl)
                return 'close_short_level'
            return None

        # === 3. ПОЗИЦИИ НЕТ -> ПОИСК ВХОДА ОТ КЛАСТЕРНОГО УРОВНЯ ===
        if buy_lvl is None and sell_lvl is None:
            self._save_debug_snapshot(fg_df, [], 'IDLE_NO_CLUSTER', 0, cl)
            return 'close_all'

        if buy_lvl is not None and sell_lvl is not None:
            corridor_pct = ((res_p - sup_p) / sup_p) * 100.0
            if corridor_pct < self.min_corridor_pct:
                self._save_debug_snapshot(fg_df, [], 'IDLE_NARROW_CL', 0, cl)
                return 'close_all'

        if self.allow_short == 1:
            if buy_lvl is not None and sell_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl), ('SELL', sell_lvl)], 'ENTER_BOTH_CL', 0, cl)
                return 'spred_all_level'
            elif buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl)], 'ENTER_SUP_CL', 0, cl)
                return 'open_long_level'
            elif sell_lvl is not None:
                pdata['levels']['sell_level'] = sell_lvl
                self._save_debug_snapshot(fg_df, [('SELL', sell_lvl)], 'ENTER_RES_CL', 0, cl)
                return 'open_short_level'
        else:
            if buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                self._save_debug_snapshot(fg_df, [('BUY', buy_lvl)], 'ENTER_SUP_CL', 0, cl)
                return 'open_long_level'

        return 'close_all'

