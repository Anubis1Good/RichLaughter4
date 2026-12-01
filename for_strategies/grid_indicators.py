import numpy as np
import pandas as pd


"""
for dc_grid
grid_cols = [col for col in df.columns if col.startswith('grid_lvl_')]
for col in grid_cols:
    ax1.plot(df[col], color='royalblue', linestyle='--', linewidth=0.8, alpha=0.7)

# Отрисовка верхнего и нижнего хедж-уровней
for hedge_col in ('uh_lvl', 'dh_lvl'):
    if hedge_col in df.columns:
        ax1.plot(df[hedge_col], color='crimson', linestyle='-', linewidth=1.2, alpha=0.9)
"""

def add_donchian_grid(
    df: pd.DataFrame,
    period_dg: int = 50,
    amount_lvl: int = 3,
    min_dp: float = 0.1,
    shift: int = 10
) -> pd.DataFrame:
    """
    add 'grid_lvl_N', 'dh_lvl', 'uh_lvl'
    """
    
    # 1. Границы диапазона и средняя линия (со сдвигом вперед на shift баров)
    min_price = df['low'].rolling(period_dg).min().shift(shift)
    max_price = df['high'].rolling(period_dg).max().shift(shift)
    diff_price = max_price - min_price
    mid_price = (max_price + min_price) / 2.0

    # 2. Делим весь диапазон на amount_lvl шагов и проверяем минимальный шаг
    raw_step = diff_price / amount_lvl
    min_step = mid_price * (min_dp / 100.0)
    step = np.maximum(raw_step, min_step)

    # 3. Откладываем (amount_lvl + 1) уровней симметрично от mid_price в обе стороны
    total_levels = amount_lvl + 1
    half_span = amount_lvl / 2.0
    
    for i in range(total_levels):
        multiplier = i - half_span
        df[f'grid_lvl_{i}'] = mid_price + multiplier * step

    # 4. Хедж-уровни на 1 шаг за пределами крайних уровней
    df['dh_lvl'] = df['grid_lvl_0'] - step
    df['uh_lvl'] = df[f'grid_lvl_{amount_lvl}'] + step

    return df