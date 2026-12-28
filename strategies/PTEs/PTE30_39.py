
from strategies.BaseTE import BaseTE
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd
from for_strategies.classic_indicators import add_adx,add_chop
from for_strategies.classic_indicators2 import add_saw_ratio
from for_strategies.help_dtypes.actions_cls import OrderCords

#Нет закрытия кроме тейка! Изменить надо! 
# 14.10.2026 возможно стоит оставить только ETC2
# 19.10.2026 смерть на V-образном развороте
class PTE30_ETC(BaseTE):
    """stop=None, take=None, \n
      work_trend=1,min_spred=5,use_long=1,use_short=1,period_adx=14,period_chop=14,period_sma_l=30,period_sma_s=15,thr_adx=30,thr_chop=40"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, work_trend=1,min_spred=5,use_long=1,use_short=1,period_adx=14,period_chop=14,period_sma_l=30,period_sma_s=15,thr_adx=30,thr_chop=40):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart':self.symbol}
        self.period_adx = period_adx
        self.period_chop = period_chop
        self.period_sma_l = period_sma_l
        self.period_sma_s = period_sma_s
        self.thr_adx = thr_adx
        self.thr_chop = thr_chop
        self.work_trend = work_trend
        self.min_spred = min_spred
        self.use_long = use_long
        self.use_short = use_short
    
    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_adx(df,self.period_adx)
        df = add_chop(df,self.period_chop)
        df['sma_s'] = df['close'].rolling(self.period_sma_s).mean()
        df['sma_l'] = df['close'].rolling(self.period_sma_l).mean()
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
    
    def _get_action_from_row(self, row):
        if row['adx'] < self.thr_adx and row['chop'] > self.thr_chop:
            # print('range')
            if not self.use_long:
                return 'open_short_step_' +str(self.min_spred)
            if not self.use_short:
                return 'open_long_step_' +str(self.min_spred)
            return 'open_all_step_' +str(self.min_spred)
        # trend
        else:
            if self.work_trend:
                # long
                if row['sma_s'] > row['sma_l'] and self.use_long:
                    # print('long')
                    return 'open_long_step_' +str(self.min_spred)
                # short
                else:
                    # print('short')
                    if self.use_short:
                        return 'open_short_step_' +str(self.min_spred)
            else:
                return 'close_all'

# 12.10.2026 попробуй соедить с дюной 
# 13.10.2026 могут быть проблемы со входами в 18:55-19:00 из-за бредового стакана
# 19.10.2026 v-образный откат убивает
class PTE30_ETC2(BaseTE):
    """stop=None, take=None, \n
      work_trend=1,min_spred=5,use_long=1,use_short=1,period_adx=14,period_chop=14,period_sma_l=30,period_sma_s=15,thr_adx=30,thr_chop=40"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, work_trend=1,min_spred=5,use_long=1,use_short=1,period_adx=14,period_chop=14,period_sma_l=30,period_sma_s=15,thr_adx=30,thr_chop=40):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart':self.symbol}
        self.period_adx = period_adx
        self.period_chop = period_chop
        self.period_sma_l = period_sma_l
        self.period_sma_s = period_sma_s
        self.thr_adx = thr_adx
        self.thr_chop = thr_chop
        self.work_trend = work_trend
        self.min_spred = min_spred
        self.use_long = use_long
        self.use_short = use_short
    
    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_adx(df,self.period_adx)
        df = add_chop(df,self.period_chop)
        df['sma_s'] = df['close'].rolling(self.period_sma_s).mean()
        df['sma_l'] = df['close'].rolling(self.period_sma_l).mean()
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
    
    def _get_action_from_row(self, row):
        if row['adx'] < self.thr_adx and row['chop'] > self.thr_chop:
            # print('range')
            if not self.use_long:
                return 'spred_short_step_' +str(self.min_spred)
            if not self.use_short:
                return 'spred_long_step_' +str(self.min_spred)
            return 'spred_all_step_' +str(self.min_spred)
        # trend
        else:
            if self.work_trend:
                # long
                if row['sma_s'] > row['sma_l'] and self.use_long:
                    # print('long')
                    return 'spred_long_step_' +str(self.min_spred)
                # short
                else:
                    # print('short')
                    if self.use_short:
                        return 'spred_short_step_' +str(self.min_spred)
            else:
                return 'close_all'

# большие проблемы. Выбрирает самый дальний аск и счетает спред от него.
class PTE31_HYPERION(BaseTE):
    """stop=None, take=None, \n
      min_spred=3, work_direction = 0, work_trend=1, large_open=100,large_close=50, n_order=1, min_step=3, \n
        period_adx=14, period_chop=14, period_sma_l=30, period_sma_s=15, thr_adx=25, thr_chop=40"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, min_spred=3, work_direction = 0, work_trend=1, large_open=100,large_close=50, n_order=1, min_step=3, period_adx=14, period_chop=14, period_sma_l=30, period_sma_s=15, thr_adx=25, thr_chop=40):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart':True,'full_glass':True}
        self.period_adx = period_adx
        self.period_chop = period_chop
        self.period_sma_l = period_sma_l
        self.period_sma_s = period_sma_s
        self.thr_adx = thr_adx
        self.thr_chop = thr_chop
        self.work_trend = work_trend
        self.large_open = large_open
        self.large_close = large_close
        self.n_order = n_order
        self.min_spred = min_spred
        self.min_step = min_step
        self.type_te = 2
        self.work_direction = work_direction
    
    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_adx(df,self.period_adx)
        df = add_chop(df,self.period_chop)
        df['sma_s'] = df['close'].rolling(self.period_sma_s).mean()
        df['sma_l'] = df['close'].rolling(self.period_sma_l).mean()
        df = self.add_slice_df(df)
        pdata['chart'] = df
        pdata['fg'] = tdata['fg']
        return pdata
    
    def get_raw_action(self,pdata):
        row = self.get_test_row(pdata['chart'])
        fg = pdata['fg']
        # print(self.symbol,fg)
        actions = []
        direction = None
        # range
        if row['adx'] < self.thr_adx and row['chop'] > self.thr_chop:
            # print('range')
            direction = 0
        # trend
        else:
            if self.work_trend:
                # long
                if row['sma_s'] > row['sma_l']:
                    # print('long')
                    direction = 1
                # short
                else:
                    # print('short')
                    direction = -1
        if self.work_direction != 0:
            if direction != self.work_direction:
                if direction == 0:
                    direction = self.work_direction
                else:
                    direction = None
        
        # print(self.symbol,'d:',direction)
        if direction is not None:
            actions = self.order_manager.get_spred_orders(fg,direction,self.min_spred,self.large_open,self.large_close,self.n_order,self.min_step)
        else:
            actions = [OrderCords(type_order='close_all_smart', is_open=False,smart_per=self.large_close)]
        return actions



class PTE32_XALATATH(BaseTE):
    """
    Минималистичный сборщик волатильности и спреда от ближайшей плотности в стакане.
    Порог плотности масштабируется от минутного объёма ленты (vol_per_min),
    а вход дополнительно фильтруется по коэффициенту пилы (add_saw_ratio) по ленте сделок.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        min_spred_steps: int = 3,
        flow_window_sec: float = 60.0,
        flow_share: float = 0.25,
        min_lots: float = 10.0,
        saw_window: int = 20,
        min_saw_ratio: float = 2.5,
        min_saw_path_steps: float = 6.0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.min_spred_steps = int(min_spred_steps)
        self.flow_window_sec = max(1.0, float(flow_window_sec))
        self.flow_share = float(flow_share)
        self.min_lots = float(min_lots)
        self.saw_window = max(2, int(saw_window))
        self.min_saw_ratio = float(min_saw_ratio)
        self.min_saw_path_steps = float(min_saw_path_steps)

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _calc_vol_per_min(self, tape_df: Optional[pd.DataFrame]) -> float:
        if tape_df is None or tape_df.empty:
            return 0.0

        vol_col = 'amount' if 'amount' in tape_df.columns else 'volume'
        if vol_col not in tape_df.columns:
            return 0.0

        df = tape_df.copy()
        df['_vol'] = pd.to_numeric(df[vol_col], errors='coerce').fillna(0.0)
        df = df[df['_vol'] > 0]
        if df.empty:
            return 0.0

        if 'time' in df.columns:
            ts = pd.to_datetime(df['time'], errors='coerce')
            valid_ts = ts.dropna()
            if not valid_ts.empty:
                end_ts = valid_ts.iloc[-1]
                df['_ts'] = ts
                win = df[df['_ts'] >= (end_ts - pd.Timedelta(seconds=self.flow_window_sec))]
                if not win.empty:
                    window_vol = float(win['_vol'].sum())
                    return window_vol * (60.0 / self.flow_window_sec)

        return float(df['_vol'].sum()) * (60.0 / self.flow_window_sec)

    def _calc_saw_metrics(self, tape_df: Optional[pd.DataFrame], step: float) -> Dict[str, float]:
        if tape_df is None or len(tape_df) < 2 or 'price' not in tape_df.columns:
            return {'saw_ratio': 0.0, 'saw_path_steps': 0.0}

        tail = tape_df.tail(self.saw_window).copy()
        res = add_saw_ratio(
            tail,
            window=min(self.saw_window, len(tail)),
            price_step=step,
            price_col='price',
            use_hl=False,
        )
        last = res.iloc[-1]
        saw_ratio = 0.0 if pd.isna(last['saw_ratio']) else float(last['saw_ratio'])
        saw_path = 0.0 if pd.isna(last['saw_path_steps']) else float(last['saw_path_steps'])
        return {
            'saw_ratio': round(saw_ratio, 2),
            'saw_path_steps': round(saw_path, 2),
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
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

        best_bid = float(bids['price'].iloc[0])
        best_ask = float(asks['price'].iloc[0])
        if best_bid <= 0 or best_ask <= best_bid:
            return {'state': 'idle'}

        step = float(self.price_step)
        tape_df = tdata.get('tape')
        vol_per_min = self._calc_vol_per_min(tape_df)
        anchor_thr = max(self.min_lots, vol_per_min * self.flow_share)
        saw = self._calc_saw_metrics(tape_df, step)

        bid_anchors = bids[bids['amount'] >= anchor_thr]
        ask_anchors = asks[asks['amount'] >= anchor_thr]

        bid_anchor = self._round_price(float(bid_anchors['price'].iloc[0])) if not bid_anchors.empty else None
        ask_anchor = self._round_price(float(ask_anchors['price'].iloc[0])) if not ask_anchors.empty else None

        buy_level = min(self._round_price(bid_anchor + step), self._round_price(best_bid)) if bid_anchor is not None else None
        sell_level = max(self._round_price(ask_anchor - step), self._round_price(best_ask)) if ask_anchor is not None else None

        spred_steps = int(round((best_ask - best_bid) / step))
        saw_ok = (
            saw['saw_ratio'] >= self.min_saw_ratio
            and saw['saw_path_steps'] >= self.min_saw_path_steps
        )

        return {
            'state': 'active',
            'best_bid': self._round_price(best_bid),
            'best_ask': self._round_price(best_ask),
            'vol_per_min': round(vol_per_min, 2),
            'anchor_thr': round(anchor_thr, 2),
            'saw_ratio': saw['saw_ratio'],
            'saw_path_steps': saw['saw_path_steps'],
            'saw_ok': bool(saw_ok),
            'spred_steps': spred_steps,
            'buy_level': buy_level,
            'sell_level': sell_level,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        buy_lvl = pdata['buy_level']
        sell_lvl = pdata['sell_level']
        step = float(self.price_step or 0.01)

        if pos_units > 0:
            target = sell_lvl if sell_lvl is not None else pdata['best_ask']
            pdata['levels']['sell_level'] = target
            return 'close_long_level'

        if pos_units < 0:
            target = buy_lvl if buy_lvl is not None else pdata['best_bid']
            pdata['levels']['buy_level'] = target
            return 'close_short_level'

        if pdata['spred_steps'] < self.min_spred_steps or not pdata['saw_ok']:
            return 'close_all'

        if self.allow_short == 1:
            if (
                buy_lvl is not None
                and sell_lvl is not None
                and int(round((sell_lvl - buy_lvl) / step)) >= self.min_spred_steps
            ):
                pdata['levels']['buy_level'] = buy_lvl
                pdata['levels']['sell_level'] = sell_lvl
                return 'spred_all_level'
            if buy_lvl is not None:
                pdata['levels']['buy_level'] = buy_lvl
                return 'open_long_level'
            if sell_lvl is not None:
                pdata['levels']['sell_level'] = sell_lvl
                return 'open_short_level'
        elif buy_lvl is not None:
            pdata['levels']['buy_level'] = buy_lvl
            return 'open_long_level'

        return 'close_all'

class PTE33_MALGANIS(BaseTE):
    """
    Сборщик волатильности по локальным «квадратам» (микро-боковикам) на тиковой ленте
    с привязкой лимитных заявок к локальной плотности в стакане.
    Границы квадрата аппроксимируются квантилями (edge_q и 1 - edge_q), а постановка
    выполняется строго на 1 шаг впереди ближайшей заявки с объёмом >= min_support_lots
    за границей квадрата (p <= low_q для бидов и p >= high_q для асков), не пересекая спред.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        allow_short: int = 1,
        tape_len: int = 20,
        edge_q: float = 0.10,
        min_box_steps: int = 4,
        zone_tol_steps: int = 1,
        min_swings: int = 3,
        min_support_lots: float = 10.0,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {
            'full_glass': self.symbol,
            'tape': self.symbol,
        }
        self.allow_short = int(allow_short)
        self.tape_len = max(6, int(tape_len))
        self.edge_q = float(edge_q)
        self.min_box_steps = int(min_box_steps)
        self.zone_tol_steps = int(zone_tol_steps)
        self.min_swings = int(min_swings)
        self.min_support_lots = float(min_support_lots)

    def _round_price(self, price: float) -> float:
        step = self.price_step or 0.01
        decimals = max(0, int(round(-np.log10(step)))) if step < 1 else 0
        return float(round(price, decimals))

    def _detect_box(self, tape_df: Optional[pd.DataFrame], step: float) -> Dict[str, Any]:
        empty = {'found': False, 'low_q': 0.0, 'high_q': 0.0, 'swings': 0, 'box_steps': 0}
        if tape_df is None or len(tape_df) < 6 or 'price' not in tape_df.columns:
            return empty

        prices = (
            pd.to_numeric(tape_df['price'].tail(self.tape_len), errors='coerce')
            .dropna()
            .to_numpy(dtype=float)
        )
        if len(prices) < 6:
            return empty

        low_q = float(np.quantile(prices, self.edge_q))
        high_q = float(np.quantile(prices, 1.0 - self.edge_q))
        box_steps = int(round((high_q - low_q) / step))
        if box_steps < self.min_box_steps:
            return empty

        tol = self.zone_tol_steps * step
        swings = 0
        last_zone = 0  # -1 = низ квадрата, +1 = верх квадрата
        for p in prices:
            if p <= low_q + tol:
                if last_zone == 1:
                    swings += 1
                last_zone = -1
            elif p >= high_q - tol:
                if last_zone == -1:
                    swings += 1
                last_zone = 1

        return {
            'found': swings >= self.min_swings,
            'low_q': self._round_price(low_q),
            'high_q': self._round_price(high_q),
            'swings': swings,
            'box_steps': box_steps,
        }

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        fg_df = tdata.get('fg')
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
            mid_idx = len(df) // 2
            asks = df.iloc[:mid_idx]
            bids = df.iloc[mid_idx:]
            asks = asks[asks['amount'] > 0].sort_values('price', ascending=True)
            bids = bids[bids['amount'] > 0].sort_values('price', ascending=False)

        if asks.empty or bids.empty:
            return {'state': 'idle'}

        step = float(self.price_step)
        best_bid = self._round_price(float(bids['price'].iloc[0]))
        best_ask = self._round_price(float(asks['price'].iloc[0]))
        if best_bid <= 0 or best_ask <= best_bid:
            return {'state': 'idle'}

        box = self._detect_box(tdata.get('tape'), step)
        tol = self.zone_tol_steps * step
        mid_price = 0.5 * (best_bid + best_ask)
        inside_box = (
            box['found']
            and (box['low_q'] - tol) <= mid_price <= (box['high_q'] + tol)
        )

        buy_level = None
        sell_level = None
        if inside_box:
            bid_supports = bids[
                (bids['price'] <= box['low_q'] + step * 0.25)
                & (bids['amount'] >= self.min_support_lots)
            ]
            if not bid_supports.empty:
                sup_price = float(bid_supports['price'].iloc[0])
                buy_level = min(self._round_price(sup_price + step), best_bid)

            ask_supports = asks[
                (asks['price'] >= box['high_q'] - step * 0.25)
                & (asks['amount'] >= self.min_support_lots)
            ]
            if not ask_supports.empty:
                res_price = float(ask_supports['price'].iloc[0])
                sell_level = max(self._round_price(res_price - step), best_ask)

        return {
            'state': 'active',
            'best_bid': best_bid,
            'best_ask': best_ask,
            'inside_box': bool(inside_box),
            'low_q': box['low_q'],
            'high_q': box['high_q'],
            'swings': box['swings'],
            'buy_level': buy_level,
            'sell_level': sell_level,
            'levels': {},
        }

    def __call__(self, pdata: Dict[str, Any], pos_units: int = 0, delta: Optional[float] = None):
        if not pdata or pdata.get('state') != 'active':
            return None

        buy_lvl = pdata['buy_level']
        sell_lvl = pdata['sell_level']

        if pos_units > 0:
            pdata['levels']['sell_level'] = sell_lvl if sell_lvl is not None else pdata['best_ask']
            return 'close_long_level'

        if pos_units < 0:
            pdata['levels']['buy_level'] = buy_lvl if buy_lvl is not None else pdata['best_bid']
            return 'close_short_level'

        if not pdata['inside_box']:
            return 'close_all'

        if self.allow_short == 1 and buy_lvl is not None and sell_lvl is not None:
            pdata['levels']['buy_level'] = buy_lvl
            pdata['levels']['sell_level'] = sell_lvl
            return 'spred_all_level'

        if buy_lvl is not None:
            pdata['levels']['buy_level'] = buy_lvl
            return 'open_long_level'

        if self.allow_short == 1 and sell_lvl is not None:
            pdata['levels']['sell_level'] = sell_lvl
            return 'open_short_level'

        return 'close_all'
