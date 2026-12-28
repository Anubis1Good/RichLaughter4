from for_strategies.classic_indicators import *
from for_strategies.classic_indicators2 import *
from for_strategies.help_indicators import *
from for_strategies.ml_indicators import *
from for_strategies.other_indicators import *
from for_strategies.pva_indicators import *
from for_strategies.pva2_indicators import *
from for_strategies.vsa_indicators import *
from for_strategies.zigzag_indicators import *
from for_strategies.grid_indicators import *
from for_strategies.fix_params import *
from utils.work_dfs.load_df import simple_load_df
from utils.drawing.chart import draw_bars_chart,draw_bars_chart_wo_vol
from utils.drawing.indicators import draw_wzp
import matplotlib.pyplot as plt
from testing.test_constants import *
# PATH_DF = '_data_for_tests\_before_opt\ALRS_5_1787155697.parquet'

df = simple_load_df(PATH_DF)
# df = df.iloc[-80:]
period=10
multiplier=3
max_period = 55

# p1=10
# p2=10
# p3=25
# p1,p2=fix_two_periods_hm(p1,p2,max_period)
# print(p1,p2,p3)
# p1,p2,p3=fix_three_periods_hm(p1,p2,p3,max_period)
# if p2 < p3:
#     p3 = p2
# print(p1,p2,p3)


    

import numpy as np
import pandas as pd


import numpy as np
import pandas as pd


def add_chart_boxes(
    df: pd.DataFrame,
    window: int = 32,
    price_step: float = 0.01,
    edge_q: float = 0.12,
    min_box_steps: int = 4,
    max_box_pct: float = 2.0,
    zone_tol_frac: float = 0.20,
    min_swings: int = 3,
    break_buf_frac: float = 0.25,
    break_bars: int = 3,
) -> pd.DataFrame:
    """
    Каузальный (без заглядывания в будущее) индикатор боковиков с защёлкиванием границ:
      1) Пока боковика нет, проверяет окно [i - window + 1 .. i] по квантилям edge_q / (1 - edge_q)
         и засчитывает касания в верхних/нижних zone_tol_frac от высоты коробки.
      2) Как только боковик подтверждён (swings >= min_swings), границы box_low и box_high
         фиксируются горизонтально и держатся, пока цена не закроется break_bars баров подряд
         за пределами коробки с буфером break_buf_frac * высота.
    """
    out = df.copy()
    n = len(out)
    win = max(6, int(window))
    step = float(price_step) if price_step and price_step > 0 else 1.0

    highs = pd.to_numeric(out['high'], errors='coerce').to_numpy(dtype=float)
    lows = pd.to_numeric(out['low'], errors='coerce').to_numpy(dtype=float)
    closes = pd.to_numeric(out['close'], errors='coerce').to_numpy(dtype=float)

    box_low = np.full(n, np.nan, dtype=float)
    box_high = np.full(n, np.nan, dtype=float)
    box_mid = np.full(n, np.nan, dtype=float)
    box_swings = np.zeros(n, dtype=int)
    in_box = np.zeros(n, dtype=int)

    active = False
    cur_low = np.nan
    cur_high = np.nan
    out_streak = 0

    for i in range(win - 1, n):
        cur_c = closes[i]
        if np.isnan(cur_c) or cur_c <= 0:
            active = False
            out_streak = 0
            continue

        if active:
            width = cur_high - cur_low
            buf = break_buf_frac * width
            if cur_c < cur_low - buf or cur_c > cur_high + buf:
                out_streak += 1
            else:
                out_streak = 0

            if out_streak >= break_bars:
                active = False
                out_streak = 0
            else:
                box_low[i] = cur_low
                box_high[i] = cur_high
                box_mid[i] = 0.5 * (cur_low + cur_high)
                in_box[i] = 1
                continue

        w_h = highs[i - win + 1 : i + 1]
        w_l = lows[i - win + 1 : i + 1]
        if np.isnan(w_h).any() or np.isnan(w_l).any():
            continue

        lq = float(np.quantile(w_l, edge_q))
        hq = float(np.quantile(w_h, 1.0 - edge_q))
        width = hq - lq
        if width <= 0:
            continue

        if (width / step) < min_box_steps or ((width / cur_c) * 100.0) > max_box_pct:
            continue

        tol = zone_tol_frac * width
        swings = 0
        last_zone = 0
        for lo, hi in zip(w_l, w_h):
            hit_low = lo <= lq + tol
            hit_high = hi >= hq - tol
            if hit_low and hit_high:
                continue
            if hit_low:
                if last_zone == 1:
                    swings += 1
                last_zone = -1
            elif hit_high:
                if last_zone == -1:
                    swings += 1
                last_zone = 1

        box_swings[i] = swings
        if swings >= min_swings and (lq - tol) <= cur_c <= (hq + tol):
            active = True
            cur_low = lq
            cur_high = hq
            out_streak = 0
            box_low[i] = cur_low
            box_high[i] = cur_high
            box_mid[i] = 0.5 * (cur_low + cur_high)
            in_box[i] = 1

    out['box_low'] = box_low
    out['box_high'] = box_high
    out['box_mid'] = box_mid
    out['box_swings'] = box_swings
    out['in_box'] = in_box
    return out

def add_chart_channels(
    df: pd.DataFrame,
    window: int = 32,
    price_step: float = 0.01,
    edge_q: float = 0.12,
    min_width_steps: int = 4,
    max_width_pct: float = 2.0,
    flat_slope_frac: float = 0.45,
    zone_tol_frac: float = 0.22,
    min_swings: int = 3,
    break_buf_frac: float = 0.30,
    break_bars: int = 4,
) -> pd.DataFrame:
    """
    Каузальный (без заглядывания в будущее) индикатор горизонтальных боковиков
    и наклонных каналов. На каждом баре i использует только данные <= i.

    Добавляет колонки:
      - ch_low: нижняя граница канала (NaN вне канала)
      - ch_high: верхняя граница канала (NaN вне канала)
      - ch_mid: центральная линия канала
      - ch_slope: наклон за 1 бар (0.0 для горизонтального боковика)
      - ch_state: 0 = нет канала, 1 = боковик, 2 = восходящий канал, -2 = нисходящий канал
    """
    out = df.copy()
    n = len(out)
    win = max(6, int(window))
    step = float(price_step) if price_step and price_step > 0 else 1.0

    highs = pd.to_numeric(out['high'], errors='coerce').to_numpy(dtype=float)
    lows = pd.to_numeric(out['low'], errors='coerce').to_numpy(dtype=float)
    closes = pd.to_numeric(out['close'], errors='coerce').to_numpy(dtype=float)

    ch_low = np.full(n, np.nan, dtype=float)
    ch_high = np.full(n, np.nan, dtype=float)
    ch_mid = np.full(n, np.nan, dtype=float)
    ch_slope = np.full(n, np.nan, dtype=float)
    ch_state = np.zeros(n, dtype=int)

    t_grid = np.arange(win, dtype=float)
    t_mean = t_grid.mean()
    t_centered = t_grid - t_mean
    t_denom = float(np.sum(t_centered ** 2))

    active = False
    start_idx = 0
    anchor = 0.0
    slope = 0.0
    off_low = 0.0
    off_high = 0.0
    state_code = 0
    out_streak = 0

    for i in range(win - 1, n):
        cur_c = closes[i]
        if np.isnan(cur_c) or cur_c <= 0:
            active = False
            out_streak = 0
            continue

        if active:
            center = anchor + slope * (i - start_idx)
            lo_bound = center + off_low
            hi_bound = center + off_high
            width = hi_bound - lo_bound
            buf = break_buf_frac * width

            if cur_c < lo_bound - buf or cur_c > hi_bound + buf:
                out_streak += 1
            else:
                out_streak = 0

            if out_streak >= break_bars:
                active = False
                out_streak = 0
            else:
                ch_low[i] = lo_bound
                ch_high[i] = hi_bound
                ch_mid[i] = 0.5 * (lo_bound + hi_bound)
                ch_slope[i] = slope
                ch_state[i] = state_code
                continue

        w_h = highs[i - win + 1 : i + 1]
        w_l = lows[i - win + 1 : i + 1]
        if np.isnan(w_h).any() or np.isnan(w_l).any():
            continue

        y_mid = 0.5 * (w_h + w_l)
        raw_slope = float(np.sum(t_centered * (y_mid - y_mid.mean())) / t_denom)
        raw_intercept = float(y_mid.mean() - raw_slope * t_mean)
        raw_line = raw_intercept + raw_slope * t_grid

        raw_width = float(
            np.quantile(w_h - raw_line, 1.0 - edge_q)
            - np.quantile(w_l - raw_line, edge_q)
        )
        if raw_width <= 0:
            continue

        drift = abs(raw_slope * (win - 1))
        if drift <= flat_slope_frac * raw_width:
            cand_slope = 0.0
            cand_line = np.full(win, float(np.median(y_mid)), dtype=float)
            cand_state = 1
        else:
            cand_slope = raw_slope
            cand_line = raw_line
            cand_state = 2 if cand_slope > 0 else -2

        o_low = float(np.quantile(w_l - cand_line, edge_q))
        o_high = float(np.quantile(w_h - cand_line, 1.0 - edge_q))
        width = o_high - o_low
        if width <= 0:
            continue

        if (width / step) < min_width_steps or ((width / cur_c) * 100.0) > max_width_pct:
            continue

        tol = zone_tol_frac * width
        swings = 0
        last_zone = 0
        for lo_r, hi_r in zip(w_l - cand_line, w_h - cand_line):
            hit_low = lo_r <= o_low + tol
            hit_high = hi_r >= o_high - tol
            if hit_low and hit_high:
                continue
            if hit_low:
                if last_zone == 1:
                    swings += 1
                last_zone = -1
            elif hit_high:
                if last_zone == -1:
                    swings += 1
                last_zone = 1

        cur_center = float(cand_line[-1])
        if swings >= min_swings and (cur_center + o_low - tol) <= cur_c <= (cur_center + o_high + tol):
            active = True
            start_idx = i
            anchor = cur_center
            slope = cand_slope
            off_low = o_low
            off_high = o_high
            state_code = cand_state
            out_streak = 0

            ch_low[i] = cur_center + o_low
            ch_high[i] = cur_center + o_high
            ch_mid[i] = cur_center + 0.5 * (o_low + o_high)
            ch_slope[i] = slope
            ch_state[i] = state_code

    out['ch_low'] = ch_low
    out['ch_high'] = ch_high
    out['ch_mid'] = ch_mid
    out['ch_slope'] = ch_slope
    out['ch_state'] = ch_state
    return out

# df = add_chart_boxes(
#     df,
#     window=32,
#     price_step=0.01,
#     edge_q=0.12,
#     min_box_steps=4,
#     max_box_pct=2.0,
#     zone_tol_frac=0.20,
#     min_swings=3,
#     break_buf_frac=0.25,
#     break_bars=3,
# )
df = add_chart_channels(
    df,
    window=32,
    price_step=0.01,
    edge_q=0.12,
    min_width_steps=4,
    max_width_pct=2.0,
    flat_slope_frac=0.45,
    zone_tol_frac=0.22,
    min_swings=3,
    break_buf_frac=0.30,
    break_bars=4,
)

print(df.tail(20))
# print(df['ave_up'].isna().sum())
# print(df[['wzp1','idx_wzp1','wzp2','idx_wzp2','wzp3','idx_wzp3','wzp4','idx_wzp4',   'wzp5',  'idx_wzp5',  'wzp6',  'idx_wzp6',   'wzp7',  'idx_wzp7',   'wzp8',  'idx_wzp8']].tail())
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10), sharex=True)

draw_bars_chart_wo_vol(df, ax=ax1)
# for kind in ('l_max', 'l_min', 'r_max','r_min'):
#     ax1.plot(df[kind])

# # Отрисовка уровней сетки (grid_lvl_0, grid_lvl_1, ...)
# grid_cols = [col for col in df.columns if col.startswith('grid_lvl_')]
# for col in grid_cols:
#     ax1.plot(df[col], color='royalblue', linestyle='--', linewidth=0.8, alpha=0.7)

# # Отрисовка верхнего и нижнего хедж-уровней
# for hedge_col in ('uh_lvl', 'dh_lvl'):
#     if hedge_col in df.columns:
#         ax1.plot(df[hedge_col], color='crimson', linestyle='-', linewidth=1.2, alpha=0.9)

# x = df.index  # если ось X числовая (0..N-1), замени на: x = np.arange(len(df))
# ax1.plot(x, df['box_high'], color='darkorange', linewidth=1.3, label='box_high')
# ax1.plot(x, df['box_low'], color='darkorange', linewidth=1.3, label='box_low')
# ax1.fill_between(
#     x,
#     df['box_low'],
#     df['box_high'],
#     where=df['in_box'] == 1,
#     color='orange',
#     alpha=0.18,
# )

# ax2.plot(x, df['box_swings'], color='teal', linewidth=1.0, label='box_swings')
# ax2.axhline(3, color='gray', linestyle='--', linewidth=0.8)

x = df.index  # если ось X числовая (0..N-1), замени на: x = np.arange(len(df))
ax1.plot(x, df['ch_high'], color='crimson', linewidth=1.3)
ax1.plot(x, df['ch_low'], color='crimson', linewidth=1.3)
ax1.fill_between(x, df['ch_low'], df['ch_high'], where=df['ch_state'] == 1, color='orange', alpha=0.18)
ax1.fill_between(x, df['ch_low'], df['ch_high'], where=df['ch_state'].abs() == 2, color='crimson', alpha=0.12)

# for kind in ('dvsai', 'dvsaima', 'dvsaiu', 'dvsaid'):
#     ax2.plot(df[kind])
# ax2.plot(df['fdi'])
# ax2.plot(df['hurst'])
# ax2.plot(df['vhf'])
# ax2.plot(df['vr'])
# ax2.plot(df['vr_z'])
# ax2.plot(df['rc_z'])
# ax2.plot(df['pct_rank'])
# ax2.plot(df['blender_score'])
# plt.plot(df['ave_up'])
# plt.plot(df['ave_down'])
# plt.plot(df['stair_pc_windowed'],color='blue')
# plt.plot(df['top_ext'],color='green')
# plt.plot(df['bottom_ext'],color='black')
# draw_wzp(df)
plt.tight_layout()
plt.show()