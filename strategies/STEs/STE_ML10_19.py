import numpy as np
import pandas as pd
from typing import List, Tuple, Optional
from strategies.BaseTE import BaseTE
from strategies.BaseMLTE import BaseMLTE
from for_strategies.classic_indicators import add_rsi,add_chop,add_adx,add_donchan_channel, add_bollinger
from for_strategies.zigzag_indicators import add_dzz_peaks,add_zigzag_window_260926, add_pattern18_zzw_260926, _last_wzp_cols
from for_strategies.help_indicators import add_ideal_pos
from for_strategies.ml_indicators import add_segmented_regression_from_end,add_find_similar_pattern_lite,add_linear_regression_window
from for_strategies.pva_indicators import add_velcro_indicator, add_integrity_index
from for_strategies.pva2_indicators import add_perdirlong, add_real_perdirlong
from for_strategies.vsa_indicators import add_CDV

from collections import OrderedDict

_WZZ_CACHE: OrderedDict = OrderedDict()
_WZZ_CACHE_MAX = 512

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

class STEML5_APEX(BaseMLTE):
    """
    «Раптор на максималках»: расширенный мульти-факторный ML-робот поиска разворотов и кризиса тренда (24 признака).
    Параметры:
      stop, take, model_name, prob_threshold,
      period, n_std, period_fast, period_slow, mode_ideal, mode_enter
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        model_name: Optional[str] = None,
        prob_threshold: float = 0.65,
        period: int = 55,
        n_std: float = 3.0,
        period_fast: int = 14,
        period_slow: int = 45,
        mode_ideal: int = 0,
        mode_enter: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take, model_name=model_name, prob_threshold=prob_threshold)
        self.period = int(period)
        self.n_std = float(n_std)
        self.period_fast = int(period_fast)
        self.period_slow = int(period_slow)
        self.mode_ideal = 'ideal_pos' if mode_ideal == 0 else 'ideal_enter'
        self.enters = (2, 1) if mode_enter == 0 else (1, 2)

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        24 строго каузальных стационарных признака (осцилляторы, волатильность, объём, свечной анализ, время).
        """
        pf = self.period_fast
        ps = self.period_slow

        close = df['close']
        open_p = df['open']
        high = df['high']
        low = df['low']
        vol = df['volume']

        bar_range = (high - low).replace(0, np.nan)
        body = (close - open_p).abs()
        tr = pd.concat([
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs()
        ], axis=1).max(axis=1)

        atr_fast = tr.rolling(pf, min_periods=pf).mean().replace(0, np.nan)
        atr_slow = tr.rolling(ps, min_periods=ps).mean().replace(0, np.nan)

        # 1. Базовые осцилляторы (быстрый и медленный масштабы)
        df = add_adx(df, pf)
        adx_fast = df['adx'] / 100.0
        df = add_adx(df, ps)
        adx_slow = df['adx'] / 100.0

        df = add_chop(df, pf)
        chop_fast = df['chop'] / 100.0
        df = add_chop(df, ps)
        chop_slow = df['chop'] / 100.0

        df = add_rsi(df, period=pf)
        rsi_fast = df['rsi'] / 100.0
        df = add_rsi(df, period=ps)
        rsi_slow = df['rsi'] / 100.0

        # 2. Каналы Дончиана и Боллинджера (положение и сжатие/расширение волатильности)
        df = add_donchan_channel(df, ps)
        dc_span = (df['max_hb'] - df['min_hb']).replace(0, np.nan)
        dc_pos = (close - df['min_hb']) / dc_span

        sma_slow = close.rolling(ps, min_periods=ps).mean()
        std_slow = close.rolling(ps, min_periods=ps).std().replace(0, np.nan)
        bb_pos = (close - sma_slow) / (2.0 * std_slow)
        bb_width = (4.0 * std_slow) / sma_slow.replace(0, np.nan)

        # 3. Измеритель кризиса / кульминации волатильности
        atr_ratio = atr_fast / atr_slow
        spread_ratio = bar_range / atr_fast
        dist_ema_fast = (close - close.ewm(span=pf, adjust=False).mean()) / atr_fast
        dist_ema_slow = (close - close.ewm(span=ps, adjust=False).mean()) / atr_slow

        # MACD гистограмма в единицах ATR
        ema_12 = close.ewm(span=max(5, pf), adjust=False).mean()
        ema_26 = close.ewm(span=max(12, ps), adjust=False).mean()
        macd_line = ema_12 - ema_26
        macd_hist = (macd_line - macd_line.ewm(span=9, adjust=False).mean()) / atr_fast

        # 4. Объёмный блок (VSA + MFI-подобный поток)
        vol_ma_fast = vol.rolling(pf, min_periods=pf).mean().replace(0, np.nan)
        vol_ma_slow = vol.rolling(ps, min_periods=ps).mean().replace(0, np.nan)
        rel_vol_fast = vol / vol_ma_fast
        rel_vol_slow = vol / vol_ma_slow

        clv = ((close - low) - (high - close)) / bar_range
        effort_res = rel_vol_fast / ((body / atr_fast) + 0.1)
        cum_pressure = (clv * rel_vol_fast).rolling(pf, min_periods=pf).mean()

        # 5. Свечной анализ и серия однонаправленных баров (Streak)
        upper_wick = (high - np.maximum(open_p, close)) / bar_range
        lower_wick = (np.minimum(open_p, close) - low) / bar_range
        bar_dir = np.sign(close - open_p)
        streak = bar_dir.rolling(8, min_periods=8).sum() / 8.0

        # 6. Нормированные импульсы (Z-score доходностей)
        z_ret_1 = close.diff(1) / atr_fast
        z_ret_4 = close.diff(4) / atr_fast
        z_ret_12 = close.diff(12) / atr_slow

        # 7. Циклическое время сессии (если есть колонка ms)
        if 'ms' in df.columns:
            dt = pd.to_datetime(df['ms'])
            minutes_day = dt.dt.hour * 60 + dt.dt.minute
            time_sin = np.sin(2.0 * np.pi * minutes_day / 1440.0)
            time_cos = np.cos(2.0 * np.pi * minutes_day / 1440.0)
        else:
            time_sin = pd.Series(0.0, index=df.index)
            time_cos = pd.Series(0.0, index=df.index)

        new_cols = pd.DataFrame({
            'adx_fast': adx_fast,
            'adx_slow': adx_slow,
            'chop_fast': chop_fast,
            'chop_slow': chop_slow,
            'rsi_fast': rsi_fast,
            'rsi_slow': rsi_slow,
            'dc_pos': dc_pos,
            'bb_pos': bb_pos,
            'bb_width': bb_width,
            'atr_ratio': atr_ratio,
            'spread_ratio': spread_ratio,
            'dist_ema_fast': dist_ema_fast,
            'dist_ema_slow': dist_ema_slow,
            'macd_hist': macd_hist,
            'rel_vol_fast': rel_vol_fast,
            'rel_vol_slow': rel_vol_slow,
            'clv': clv,
            'effort_res': effort_res,
            'cum_pressure': cum_pressure,
            'upper_wick': upper_wick,
            'lower_wick': lower_wick,
            'streak': streak,
            'z_ret_1': z_ret_1,
            'z_ret_4': z_ret_4,
            'z_ret_12': z_ret_12,
            'time_sin': time_sin,
            'time_cos': time_cos,
        }, index=df.index)

        # Удаляем одноимённые колонки при повторном вызове и присоединяем одним блоком (без фрагментации!)
        df = df.drop(columns=[c for c in new_cols.columns if c in df.columns])
        df = pd.concat([df, new_cols], axis=1)

        feature_cols = list(new_cols.columns)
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

class STEML6_SOFTLOCK(BaseMLTE):
    """
    Быстрая векторная версия мульти-индикаторного ML-робота без оконного Зигзага.
    Использует: RSI, CDV_RSI, Velcro, Pedals, RealPedals, CHOP, ADX, IntegrityIndex, Bollinger.
    Все периоды индикаторов настраиваются индивидуально.
    """

    def __init__(
        self,
        symbol: str = 'Test',
        price_step: Optional[float] = None,
        mode: Optional[str] = None,
        stop: Optional[float] = None,
        take: Optional[float] = None,
        model_name: Optional[str] = None,
        prob_threshold: float = 0.65,
        # Параметры разметки цели (используются только при обучении в ModelTrainer)
        period_target: int = 55,
        n_std_target: float = 3.0,
        mode_ideal: int = 0,
        # Настраиваемые параметры всех твоих быстрых индикаторов
        period_rsi: int = 14,
        period_cdv_rsi: int = 14,
        period_velcro: int = 15,
        period_pdl: int = 20,
        period_rpdl: int = 20,
        period_chop: int = 14,
        period_adx: int = 14,
        period_ii: int = 14,
        period_bb: int = 20,
        mult_bb: float = 2.0,
        mode_enter: int = 0,
    ):
        super().__init__(symbol, price_step, mode, stop, take, model_name=model_name, prob_threshold=prob_threshold)
        self.period_target = int(period_target)
        self.n_std_target = float(n_std_target)
        self.mode_ideal = 'ideal_pos' if mode_ideal == 0 else 'ideal_enter'

        self.period_rsi = int(period_rsi)
        self.period_cdv_rsi = int(period_cdv_rsi)
        self.period_velcro = int(period_velcro)
        self.period_pdl = int(period_pdl)
        self.period_rpdl = int(period_rpdl)
        self.period_chop = int(period_chop)
        self.period_adx = int(period_adx)
        self.period_ii = int(period_ii)
        self.period_bb = int(period_bb)
        self.mult_bb = float(mult_bb)

        self.enters = (2, 1) if mode_enter == 0 else (1, 2)

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        14 векторных стационарных признаков без оконного Зигзага.
        """
        df = df.copy()
        if 'direction' not in df.columns:
            df['direction'] = (df['close'] >= df['open']).astype(int) * 2 - 1
        if 'middle' not in df.columns:
            df['middle'] = (df['high'] + df['low']) / 2.0

        # 1. Классический RSI
        df = add_rsi(df, self.period_rsi)
        rsi_norm = df['rsi'] / 100.0

        # 2. CDV и RSI от CDV
        df = add_CDV(df)
        df = add_rsi(df, self.period_cdv_rsi, 'cdv')
        cdv_rsi_norm = df['rsi'] / 100.0

        # 3. Velcro (предварительно считаем канал Дончиана для max_hb / min_hb)
        df = add_donchan_channel(df, self.period_velcro)
        df = add_velcro_indicator(df, self.period_velcro)
        velcro_norm = df['velcro'] / 100.0

        # 4. PerDirLong и RealPerDirLong (педали)
        df = add_perdirlong(df, self.period_pdl)
        pedal_norm = df['pedal'] / 100.0
        wpedal_norm = df['wpedal'] / 100.0
        diff_pedals_norm = df['diff_pedals'] / 100.0

        df = add_real_perdirlong(df, self.period_rpdl)
        real_pedal_norm = df['real_pedal'] / 100.0
        real_wpedal_norm = df['real_wpedal'] / 100.0
        real_diff_pedals_norm = df['real_diff_pedals'] / 100.0

        # 5. CHOP, ADX и Integrity Index
        df = add_chop(df, self.period_chop)
        chop_norm = df['chop'] / 100.0

        df = add_adx(df, self.period_adx)
        adx_norm = df['adx'] / 100.0

        df = add_integrity_index(df, self.period_ii)
        ii_norm = df['ii'] / 100.0

        # 6. Bollinger Bands (позиция внутри полос и относительная ширина)
        df = add_bollinger(df, self.period_bb, multiplier=self.mult_bb)
        bbu_col = 'bbu' if 'bbu' in df.columns else 'top_bb'
        bbd_col = 'bbd' if 'bbd' in df.columns else 'bot_bb'
        sma_col = 'sma' if 'sma' in df.columns else 'middle_bb'

        bb_span = (df[bbu_col] - df[bbd_col]).replace(0, np.nan)
        bb_pos = (df['close'] - df[bbd_col]) / bb_span
        bb_width = bb_span / df[sma_col].replace(0, np.nan)

        feat_df = pd.DataFrame({
            'sl_rsi': rsi_norm,
            'sl_cdv_rsi': cdv_rsi_norm,
            'sl_velcro': velcro_norm,
            'sl_pedal': pedal_norm,
            'sl_wpedal': wpedal_norm,
            'sl_diff_pedals': diff_pedals_norm,
            'sl_real_pedal': real_pedal_norm,
            'sl_real_wpedal': real_wpedal_norm,
            'sl_real_diff_pedals': real_diff_pedals_norm,
            'sl_chop': chop_norm,
            'sl_adx': adx_norm,
            'sl_ii': ii_norm,
            'sl_bb_pos': bb_pos,
            'sl_bb_width': bb_width,
        }, index=df.index)

        df = df.drop(columns=[c for c in feat_df.columns if c in df.columns])
        df = pd.concat([df, feat_df], axis=1)

        return df, list(feat_df.columns)

    def prepare_target(self, df: pd.DataFrame) -> pd.Series:
        """Разметка точек разворота по ZigZag (вызывается ТОЛЬКО в ModelTrainer)."""
        df = add_dzz_peaks(df, n_std=self.n_std_target, period=self.period_target)
        df = add_ideal_pos(df)
        return df[self.mode_ideal]

    def _get_action_from_row(self, row):
        if row['signal'] == self.enters[0]:
            return 'open_long'
        if row['signal'] == self.enters[1]:
            return 'open_short'
        return None