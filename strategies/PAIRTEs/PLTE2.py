# only dynamic grid

import pandas as pd
import numpy as np
from typing import Dict, Any, Tuple
from strategies.BaseTE import BaseTE
from for_strategies.grid_indicators import add_donchian_grid
from for_strategies.fix_params import fix_two_periods_hm


class LTEP2a_(BaseTE):
    """
    """
    def __init__(self, symbol = 'Test', price_step = None, mode = None, stop = None, take = None, symbol2: str = 'Test2',amount_lvl=3,first_long=1,period_dg=100,min_dp=0.1,shift_dg=10,max_period=200):
        super().__init__(symbol, price_step, mode, stop, take)
        self.symbol2 = symbol2
        self.symbols = (self.symbol, self.symbol2)
        self.needs_info = {
            'chart': self.symbol,
            'poss': (self.symbol, self.symbol2),
        }
        self.amount_lvl = amount_lvl
        self.first_long = first_long
        self.min_dp = min_dp
        self.period_dg,self.shift_dg = fix_two_periods_hm(period_dg,shift_dg,max_period)
        self.top_hadge = False
        self.bottom_hadge = False
        self.positions: Dict[str, float] = {self.symbol: 0, self.symbol2: 0}

    def preprocessing(self, tdata):
        poss = tdata.get('poss')
        if isinstance(poss, dict):
            for s in self.symbols:
                if s in poss:
                    raw_amt = float(poss[s].get('amount', 0))
                    lot = self.lot_map.get(s, 1)
                    self.positions[s] = raw_amt / lot if lot else raw_amt
        pdata = {}
        df = tdata['chart']
        df = add_donchian_grid(df,self.period_dg,self.amount_lvl,self.min_dp,self.shift_dg)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
    
    def get_raw_action(self, pdata):
        df = pdata['chart']
        iat = pdata['idx'] if pdata.get('fast_mode') and 'idx' in pdata else -1 
        row = df.iat[iat]

class LTEP2a_(BaseTE):
    """
    symbol2: str = 'Test2', amount_lvl: int = 3, first_long: int = 1, period_dg: int = 100, min_dp: float = 0.1, shift_dg: int = 10, max_period: int = 200,
    Динамический парный реверс грид-бот с хеджем на базе канала Дончиана.
    """
    def __init__(
        self,
        symbol: str = 'Test',
        price_step: float = None,
        mode: Any = None,
        stop: Any = None,
        take: Any = None,
        symbol2: str = 'Test2',
        amount_lvl: int = 3,
        first_long: int = 1,
        period_dg: int = 100,
        min_dp: float = 0.1,
        shift_dg: int = 10,
        max_period: int = 200,
    ):
        super().__init__(symbol, price_step, mode, stop, take)
        self.symbol2 = symbol2
        self.symbols = (self.symbol, self.symbol2)
        
        self.needs_info = {
            'chart': self.symbol,
            'poss': (self.symbol, self.symbol2),
        }
        
        self.amount_lvl = int(amount_lvl)
        self.max_pos = self.amount_lvl + 1
        self.hedge_pos = self.max_pos
        
        self.first_long = bool(first_long)
        self.min_dp = min_dp
        self.period_dg, self.shift_dg = fix_two_periods_hm(period_dg, shift_dg, max_period)
        
        self.top_hedge = False
        self.bottom_hedge = False
        self.positions: Dict[str, float] = {self.symbol: 0.0, self.symbol2: 0.0}
        
        self.grid_cols = [f'grid_lvl_{i}' for i in range(self.amount_lvl + 1)]

    def preprocessing(self, tdata: Dict[str, Any]) -> Dict[str, Any]:
        poss = tdata.get('poss')
        if isinstance(poss, dict):
            for s in self.symbols:
                if s in poss:
                    self.positions[s] = float(poss[s].get('amount', 0.0))
                    
        df = tdata['chart']
        df = add_donchian_grid(df, self.period_dg, self.amount_lvl, self.min_dp, self.shift_dg)
        df = self.add_slice_df(df)
        return {'chart': df}

    def get_pos_on_grid(self, row: pd.Series) -> Tuple[Any, Any, int, int]:
        close_price = float(row['close'])
        dh_lvl = row['dh_lvl']
        uh_lvl = row['uh_lvl']

        if pd.isna(dh_lvl) or pd.isna(uh_lvl):
            return 0, 0, 0, 0

        if close_price < float(dh_lvl):
            self.bottom_hedge = True
            self.top_hedge = False
            return (self.hedge_pos, -self.hedge_pos, self.max_pos, -self.max_pos)

        if close_price > float(uh_lvl):
            self.top_hedge = True
            self.bottom_hedge = False
            return (self.hedge_pos, -self.hedge_pos, self.max_pos, -self.max_pos)

        self.top_hedge = False
        self.bottom_hedge = False

        new_pos_long, new_pos_short = None, None
        max_pos_long, max_pos_short = 0, 0

        for col in self.grid_cols:
            lvl = float(row[col])
            if close_price <= lvl:
                max_pos_long += 1
                new_pos_long = max_pos_long - 1
            if close_price >= lvl:
                max_pos_short -= 1
                new_pos_short = max_pos_short + 1

        return new_pos_long, new_pos_short, max_pos_long, max_pos_short

    def get_need_pos(self, pos_data: Tuple[Any, Any, int, int]) -> Dict[str, Any]:
        new_pos_long, new_pos_short, max_pos_long, max_pos_short = pos_data
        s_l, s_s = (self.symbols[0], self.symbols[1]) if self.first_long else (self.symbols[1], self.symbols[0])
        
        cur_pos_l = self.positions.get(s_l, 0.0)
        cur_pos_s = self.positions.get(s_s, 0.0)

        if cur_pos_l >= max_pos_long:
            new_pos_long = max_pos_long
        if cur_pos_s <= max_pos_short:
            new_pos_short = max_pos_short

        return {
            s_l: new_pos_long,
            s_s: new_pos_short,
        }

    def get_raw_action(self, pdata: Dict[str, Any]) -> Dict[str, Any]:
        df = pdata['chart']
        iat = pdata['idx'] if pdata.get('fast_mode') and 'idx' in pdata else -1
        row = df.iloc[iat]

        pos_data = self.get_pos_on_grid(row)
        return self.get_need_pos(pos_data)
