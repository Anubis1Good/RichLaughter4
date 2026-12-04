import numpy as np
import pandas as pd
from typing import List, Tuple, Optional
from strategies.BaseTE import BaseTE
from strategies.BaseMLTE import BaseMLTE
from for_strategies.classic_indicators import add_rsi,add_chop,add_adx,add_donchan_channel
from for_strategies.zigzag_indicators import add_dzz_peaks,add_analys_dzz
from for_strategies.help_indicators import add_ideal_pos
from for_strategies.ml_indicators import add_segmented_regression_from_end,add_find_similar_pattern_lite,add_linear_regression_window
from sklearn.tree import DecisionTreeClassifier

class STEML2_NEWAVE(BaseTE):
    """stop=None, take=None, period=60, min_points=5, multiplier=1, threshold=30"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, period=60, min_points=5, multiplier=1, threshold=30):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}
        self.period = period
        self.min_points = min_points
        self.multiplier = multiplier
        self.threshold = threshold

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_segmented_regression_from_end(df, self.period, self.multiplier, self.min_points)
        df = add_rsi(df, self.period)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
    
    def _get_action_from_row(self, row):
        if row['upper_channel'] < row['close'] and row['rsi'] > 100 - self.threshold:
            return 'open_short'
        if row['lower_channel'] > row['close'] and row['rsi'] < self.threshold:
            return 'open_long'
        
class STEML2_TUNNELER(BaseTE):
    """stop=None, take=None, period_lr=70, buf_mode='std',buf_mult=1, slope_trend=0.5
    \n
    buf_mode in 'std' | 'maxdev' | 'pct'"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, period_lr=70, buf_mode='std',buf_mult=1, slope_trend=0.02):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}
        self.period_lr = period_lr
        self.buf_mode = buf_mode
        self.buf_mult = buf_mult
        self.slope_trend = slope_trend

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_linear_regression_window(df,self.period_lr,self.buf_mode,self.buf_mult)
        df['nl'] = df['high'] - df['close'] > df['close'] - df['low']
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata
    
    def _get_action_from_row(self, row):
        can_long = True
        can_short = True
        if row['lr_slope_pct'] > self.slope_trend: #long
            can_short = False
        if row['lr_slope_pct'] < -self.slope_trend: #short
            can_long = False

        if row['lr_upper'] <= row['high'] and not row['nl']:
            if can_short:
                return 'open_short'
            return 'close_long'
        if row['lr_lower'] >= row['low'] and row['nl']:
            if can_long:
                return 'open_long'
            return 'close_short'

            
#TODO Переделать
class STEML2_SID(BaseTE):
    """stop=None, take=None, period=200, window=10, forecast_length=5, threshold=30, percent_threshold=0.1
    \n
    """
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, period=200, window=10, forecast_length=5, threshold=30, percent_threshold=0.1):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}
        self.period = period
        self.window = window
        self.forecast_length = forecast_length
        self.threshold = threshold
        self.percent_threshold = percent_threshold

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_rsi(df, self.window)
        df = add_find_similar_pattern_lite(df, self.window, self.period, forecast_length=self.forecast_length)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata

    def _get_action_from_row(self, row):
        if row is None:
            return None
        
        delta_fc = (row['forecast_high'] - row['forecast_low']) / 10
        
        if row['close'] > row['forecast_high'] - delta_fc:
            if row['per_fs'] > self.percent_threshold and row['rsi'] > 100 - self.threshold:
                return 'open_short'
            else:
                return 'close_long'
        
        if row['close'] < row['forecast_low'] + delta_fc:
            if row['per_fs'] > self.percent_threshold and row['rsi'] < self.threshold:
                return 'open_long'
            else:
                return 'close_short'
        
        return None
            
#что-то интересное         
class STEML2_TRENDWAVE(BaseTE):
    """stop=None, take=None, period=60, min_points=5, multiplier=1, threshold_enter=40, threshold_exit=20"""
    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None, period=60, min_points=5, multiplier=1, threshold_enter=40, threshold_exit=20):
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}
        self.period = period
        self.min_points = min_points
        self.multiplier = multiplier
        self.threshold_enter = threshold_enter
        self.threshold_exit = threshold_exit

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = add_segmented_regression_from_end(df, self.period, self.multiplier, self.min_points)
        df = add_rsi(df, self.period)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata

    def _get_action_from_row(self, row):
        if row['upper_channel'] < row['close']:
            if row['rsi'] > 100 - self.threshold_enter and row['regression_slope'] < 0:
                return 'open_short'
            if row['rsi'] > 100 - self.threshold_exit:
                return 'close_long'
        
        if row['lower_channel'] > row['close']:
            if row['rsi'] < self.threshold_enter and row['regression_slope'] > 0:
                return 'open_long'
            if row['rsi'] < self.threshold_exit:
                return 'close_short'
        
        return None
            

class STEML3_RAPTOR(BaseMLTE):
    """
    Предобученный ML-робот поиска разворотов (наследник BaseMLTE).
    Параметры: stop, take, model_name, prob_threshold, period, n_std, period_dc, period_rsi, period_adx, mode_ideal, mode_enter
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        model_name: Optional[str] = None,
        prob_threshold: float = 0.55,
        period: int = 55,
        n_std: float = 3.0,
        period_dc: int = 30,
        period_rsi: int = 30,
        period_adx: int = 30,
        mode_ideal: int = 0,
        mode_enter: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take, model_name=model_name, prob_threshold=prob_threshold)
        self.period = period
        self.n_std = n_std
        self.period_dc = period_dc
        self.period_rsi = period_rsi
        self.period_adx = period_adx
        self.mode_ideal = 'ideal_pos' if mode_ideal == 0 else 'ideal_enter'
        self.enters = (2, 1) if mode_enter == 0 else (1, 2)

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """Строго каузальные стационарные признаки (без заглядывания в будущее)."""
        df = add_donchan_channel(df, self.period_dc)
        df = add_adx(df, self.period_adx)
        df['adx_norm'] = df['adx'] / 100.0

        df = add_chop(df, self.period_adx)
        df['chop_norm'] = df['chop'] / 100.0

        df = add_rsi(df, period=self.period_rsi)
        df['rsi_norm'] = df['rsi'] / 100.0

        # Относительное положение цены внутри канала Дончиана (0..1)
        dc_span = (df['max_hb'] - df['min_hb']).replace(0, np.nan)
        df['dc_pos'] = (df['close'] - df['min_hb']) / dc_span

        # Относительный объём к скользящему среднему
        vol_ma = df['volume'].rolling(self.period_dc, min_periods=1).mean().replace(0, np.nan)
        df['rel_volume'] = df['volume'] / vol_ma

        # Нормированная доходность свечи
        df['ret_1'] = df['close'].pct_change(1)
        df['ret_5'] = df['close'].pct_change(5)

        feature_cols = ['dc_pos', 'adx_norm', 'chop_norm', 'rsi_norm', 'rel_volume', 'ret_1', 'ret_5']
        return df, feature_cols

    def prepare_target(self, df: pd.DataFrame) -> pd.Series:
        """Разметка точек разворота по ZigZag (вызывается ТОЛЬКО при обучении в ModelTrainer)."""
        df = add_dzz_peaks(df, n_std=self.n_std, period=self.period)
        df = add_ideal_pos(df)
        return df[self.mode_ideal]

    def _get_action_from_row(self, row):
        if row['signal'] == self.enters[0]:
            return 'open_long'
        if row['signal'] == self.enters[1]:
            return 'open_short'
        return None
    

class STEML4_SMCVSA(BaseMLTE):
    """
    Объёмно-структурный ML-робот (VSA + SMC) с разметкой по методу Тройного Барьера (Triple Barrier).
    Параметры:
      stop, take, model_name, prob_threshold,
      period_vsa, period_smc, horizon, tp_pct, sl_pct, mode_enter
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        model_name: Optional[str] = None,
        prob_threshold: float = 0.55,
        period_vsa: int = 20,
        period_smc: int = 40,
        horizon: int = 16,
        tp_pct: float = 0.006,
        sl_pct: float = 0.003,
        mode_enter: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take, model_name=model_name, prob_threshold=prob_threshold)
        self.period_vsa = int(period_vsa)
        self.period_smc = int(period_smc)
        self.horizon = int(horizon)
        self.tp_pct = float(tp_pct)
        self.sl_pct = float(sl_pct)
        self.enters = (2, 1) if mode_enter == 0 else (1, 2)

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        Строго каузальные стационарные признаки VSA и SMC.
        Зависят только от баров [i - window .. i], полностью детерминированы в скользящем окне.
        """
        high = df['high']
        low = df['low']
        open_p = df['open']
        close = df['close']
        vol = df['volume']

        bar_range = (high - low).replace(0, np.nan)
        body = (close - open_p).abs()

        # --- 1. VSA-признаки (Volume Spread Analysis) ---
        avg_vol = vol.rolling(self.period_vsa, min_periods=self.period_vsa).mean().replace(0, np.nan)
        avg_range = bar_range.rolling(self.period_vsa, min_periods=self.period_vsa).mean().replace(0, np.nan)

        df['vsa_rel_vol'] = vol / avg_vol
        df['vsa_rel_spread'] = bar_range / avg_range
        df['vsa_clv'] = ((close - low) - (high - close)) / bar_range
        df['vsa_effort_res'] = df['vsa_rel_vol'] / ((body / avg_range) + 0.1)
        signed_vol = df['vsa_clv'] * df['vsa_rel_vol']
        df['vsa_cum_pressure'] = signed_vol.rolling(self.period_vsa, min_periods=self.period_vsa).mean()

        # --- 2. SMC-признаки (Smart Money Concepts) ---
        upper_wick = high - np.maximum(open_p, close)
        lower_wick = np.minimum(open_p, close) - low
        df['smc_upper_wick'] = upper_wick / bar_range
        df['smc_lower_wick'] = lower_wick / bar_range

        smc_high = high.rolling(self.period_smc, min_periods=self.period_smc).max()
        smc_low = low.rolling(self.period_smc, min_periods=self.period_smc).min()
        smc_span = (smc_high - smc_low).replace(0, np.nan)
        df['smc_zone'] = (close - smc_low) / smc_span

        fvg_bull = np.maximum(0.0, low - high.shift(2)) / avg_range
        fvg_bear = np.maximum(0.0, low.shift(2) - high) / avg_range
        df['smc_fvg_net'] = (fvg_bull - fvg_bear).rolling(5, min_periods=5).sum()

        prev_high = high.shift(1).rolling(self.period_vsa, min_periods=self.period_vsa).max()
        prev_low = low.shift(1).rolling(self.period_vsa, min_periods=self.period_vsa).min()
        df['smc_sweep_high'] = ((high > prev_high) & (close < prev_high)).astype(float)
        df['smc_sweep_low'] = ((low < prev_low) & (close > prev_low)).astype(float)

        feature_cols = [
            'vsa_rel_vol',
            'vsa_rel_spread',
            'vsa_clv',
            'vsa_effort_res',
            'vsa_cum_pressure',
            'smc_upper_wick',
            'smc_lower_wick',
            'smc_zone',
            'smc_fvg_net',
            'smc_sweep_high',
            'smc_sweep_low',
        ]
        return df, feature_cols

    def prepare_target(self, df: pd.DataFrame) -> pd.Series:
        """
        Разметка методом Тройного Барьера (Triple Barrier Labeling).
        Вызывается ТОЛЬКО при обучении в ModelTrainer:
          2 -> первым пробит верхний тейк (+tp_pct) раньше стопа (-sl_pct)
          1 -> первым пробит нижний тейк (-tp_pct) раньше стопа (+sl_pct)
          0 -> ни один тейк не достигнут первым за horizon баров (флэт / шум)
        """
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        n = len(df)
        labels = np.zeros(n, dtype=np.float64)

        for i in range(n - self.horizon):
            entry = closes[i]
            if entry <= 0 or np.isnan(entry):
                continue

            long_tp = entry * (1.0 + self.tp_pct)
            long_sl = entry * (1.0 - self.sl_pct)

            short_tp = entry * (1.0 - self.tp_pct)
            short_sl = entry * (1.0 + self.sl_pct)

            long_win_bar = None
            short_win_bar = None

            # Проверяем пробой барьеров на горизонте [i+1 .. i+horizon]
            long_alive = True
            short_alive = True
            for step_ahead in range(1, self.horizon + 1):
                h = highs[i + step_ahead]
                l = lows[i + step_ahead]

                if long_alive:
                    if l <= long_sl:
                        long_alive = False
                    elif h >= long_tp:
                        long_win_bar = step_ahead
                        long_alive = False

                if short_alive:
                    if h >= short_sl:
                        short_alive = False
                    elif l <= short_tp:
                        short_win_bar = step_ahead
                        short_alive = False

                if not long_alive and not short_alive:
                    break

            if long_win_bar is not None and short_win_bar is None:
                labels[i] = 2.0
            elif short_win_bar is not None and long_win_bar is None:
                labels[i] = 1.0
            elif long_win_bar is not None and short_win_bar is not None:
                labels[i] = 2.0 if long_win_bar < short_win_bar else 1.0
            else:
                labels[i] = 0.0

        return pd.Series(labels, index=df.index)

    def _get_action_from_row(self, row):
        if row['signal'] == self.enters[0]:
            return 'open_long'
        if row['signal'] == self.enters[1]:
            return 'open_short'
        return None
