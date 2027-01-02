import os
import re
import sys
import sqlite3
import shutil
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from utils.metrics.add_fee_fut import get_fut_fee


def _extract_ws_name(bot_series: pd.Series) -> pd.Series:
    """
    Извлекает чистое имя класса стратегии из технического имени бота.
    Пример: 'LiteInvest_stockLI_5_STEML6_SOFTLOCK_softlock_stocks_...' -> 'STEML6_SOFTLOCK'
    """
    pattern = r'_(?:[1-9]\d*)_([A-Z]+\d*[A-Z0-9]*_[A-Z0-9_]+?)(?:_(?:None|True|False|-?\d|softlock|hardlock|apex|raptor|smc|ALL|[A-Z]{4,5}_))'
    extracted = bot_series.str.extract(pattern, expand=False)

    # Запасной разбор по токенам, если параметры нестандартные
    fallback = []
    for full_name, ext_val in zip(bot_series, extracted):
        if pd.notna(ext_val):
            fallback.append(ext_val)
            continue
        tokens = str(full_name).split('_')
        # Ищем токен после таймфрейма (числа)
        tf_idx = next((i for i, t in enumerate(tokens) if t.isdigit()), -1)
        if tf_idx != -1 and tf_idx + 2 < len(tokens):
            fallback.append(f"{tokens[tf_idx + 1]}_{tokens[tf_idx + 2]}")
        elif tf_idx != -1 and tf_idx + 1 < len(tokens):
            fallback.append(tokens[tf_idx + 1])
        else:
            fallback.append(str(full_name))
    return pd.Series(fallback, index=bot_series.index)


STRATEGY_TYPE_COLORS = {
    'STE': {'bg_color': '#FFFF00', 'font_color': '#000000'},  # Жёлтый
    'PTE': {'bg_color': '#FF0000', 'font_color': '#00FF00'},  # Красный
    'LTE': {'bg_color': '#42AAFF', 'font_color': '#000000'},  # Голубой
    'UTE': {'bg_color': '#14b850', 'font_color': '#000000'},  # Зелёный
    'WTE': {'bg_color': '#1912af', 'font_color': '#FFFFFF'},  # Синий
    'VTE': {'bg_color': '#ff2ede', 'font_color': '#FFFFFF'},  # Фиолетовый
}


def _style_worksheet(worksheet, workbook, df: pd.DataFrame, start_col: int = 1):
    """Применяет фирменное цветовое оформление, подсветку типов стратегий и ширину колонок."""
    header_fmt = workbook.add_format({
        'bold': True,
        'bg_color': '#2B333E',
        'font_color': '#FFFFFF',
        'border': 1,
        'align': 'center',
        'valign': 'vcenter',
    })
    neg_fmt = workbook.add_format({'bg_color': '#FFC7CE', 'font_color': '#9C0006'})
    type_formats = {
        prefix: workbook.add_format({**style, 'bold': True})
        for prefix, style in STRATEGY_TYPE_COLORS.items()
    }

    for idx, col_name in enumerate(df.columns):
        col_pos = idx + start_col
        worksheet.write(0, col_pos, col_name, header_fmt)

        if df.empty:
            worksheet.set_column(col_pos, col_pos, len(col_name) + 4)
            continue

        max_val_len = df[col_name].astype(str).map(len).max()
        width = min(max(int(max_val_len), len(col_name)) + 3, 55)
        worksheet.set_column(col_pos, col_pos, width)

        # Цветовая маркировка колонок ws_name и ws_type по типу стратегии
        if col_name in ('ws_name', 'ws_type'):
            for row_idx, val in enumerate(df[col_name], start=1):
                prefix = str(val)[:3].upper()
                if prefix in type_formats:
                    worksheet.write(row_idx, col_pos, val, type_formats[prefix])
            continue

        if pd.api.types.is_numeric_dtype(df[col_name]) and col_name not in ('bot_id', 'tf', 'direction'):
            last_row = len(df)
            worksheet.conditional_format(1, col_pos, last_row, col_pos, {
                'type': 'cell',
                'criteria': 'less than',
                'value': 0,
                'format': neg_fmt,
            })

            is_inverse = ('rank' in col_name) or ('dd' in col_name) or ('fee' in col_name and 'per' not in col_name)
            worksheet.conditional_format(1, col_pos, last_row, col_pos, {
                'type': '3_color_scale',
                'min_color': '#00B0F0' if is_inverse else '#DA9694',
                'mid_color': '#FFFFFF',
                'max_color': '#DA9694' if is_inverse else '#00B0F0',
            })


def analyze_sim_db(
    db_path: str = 'dbs/sim_MAIN_TEST_WEEKDAYS.db',
    output_folder: str = '_test_results/online_sim',
    period_mode: str = 'all',  # 'all' (всё время), '14d' (14 дней), 'last' (сегодня)
    need_plots: bool = True,
):
    if not os.path.exists(db_path):
        print(f"База данных не найдена: {db_path}")
        return

    os.makedirs(output_folder, exist_ok=True)
    db_name = os.path.splitext(os.path.basename(db_path))[0]

    date_filter = ""
    params = ()
    if period_mode == '14d':
        suffix = "14Days"
        date_filter = "WHERE hp.close_timestamp >= datetime('now', '-14 days')"
    elif period_mode == 'last':
        suffix = "Last"
        date_filter = "WHERE DATE(hp.close_timestamp) = DATE('now', 'localtime')"
    else:
        suffix = "All"

    conn = sqlite3.connect(db_path)
    # 1. Выгрузка сделок в разрезе (робот + тикер) с расчётом просадок и доходностей в %
    query_total = f"""
        SELECT
            r.id AS bot_id,
            r.granularity AS tf,
            r.name AS bot,
            t.name AS ticker,
            MIN(hp.open_timestamp) AS start_trade_date,
            MAX(hp.close_timestamp) AS last_trade_date,
            COUNT(*) AS total_trades,
            SUM(hp.amount) AS total_lots,
            ROUND(AVG(hp.close_price), 4) AS avg_close_price,
            ROUND(SUM(hp.result), 4) AS total_result,
            ROUND(SUM(hp.fee), 4) AS total_fee,
            ROUND(SUM(hp.result_fee), 4) AS total_result_fee,
            ROUND(SUM(hp.result * 100.0 / NULLIF(hp.open_price * hp.amount, 0)), 2) AS total_per,
            ROUND(SUM(hp.result_fee * 100.0 / NULLIF(hp.open_price * hp.amount, 0)), 2) AS total_fee_per,
            ROUND(AVG(CASE
                WHEN hp.result_fee < 0
                THEN ABS(hp.result_fee) * 100.0 / NULLIF(hp.open_price * hp.amount, 0)
                ELSE 0
            END), 2) AS avgdd,
            ROUND(MAX(CASE
                WHEN hp.result_fee < 0
                THEN ABS(hp.result_fee) * 100.0 / NULLIF(hp.open_price * hp.amount, 0)
                ELSE 0
            END), 2) AS maxdd,
            ROUND(AVG(hp.result_fee * 100.0 / NULLIF(hp.open_price * hp.amount, 0)), 2) AS avgt,
            ROUND(MAX(hp.result_fee * 100.0 / NULLIF(hp.open_price * hp.amount, 0)), 2) AS maxp,
            ROUND(AVG(CASE WHEN hp.result_fee >= 0 THEN 1.0 ELSE 0.0 END) * 100, 2) AS win_rate,
            ROUND(
                SUM(CASE WHEN hp.result_fee > 0 THEN hp.result_fee ELSE 0 END) /
                NULLIF(ABS(SUM(CASE WHEN hp.result_fee < 0 THEN hp.result_fee ELSE 0 END)), 0),
                2
            ) AS profit_factor
        FROM history_positions hp
        JOIN robots r ON hp.robot_id = r.id
        JOIN tickers t ON hp.ticker_id = t.id
        {date_filter}
        GROUP BY r.id, r.name, t.name
    """

    df_total = pd.read_sql_query(query_total, conn, params=params)

    # 2. Текущие открытые виртуальные позиции
    query_open = """
        SELECT
            r.name AS bot,
            t.name AS ticker,
            p.direction,
            p.amount,
            p.open_price,
            p.open_timestamp
        FROM positions p
        JOIN robots r ON p.robot_id = r.id
        JOIN tickers t ON p.ticker_id = t.id
        ORDER BY t.name, r.name
    """
    df_open = pd.read_sql_query(query_open, conn)

    if df_total.empty:
        print(f"[{db_name}] Пока нет закрытых виртуальных сделок за период ({suffix}).")
        conn.close()
        return

    # Выделяем чистое имя стратегии (ws_name) и семейство (ws_type)
    df_total['ws_name'] = _extract_ws_name(df_total['bot'])
    df_total['ws_type'] = df_total['ws_name'].str[:3]

    # Считаем торговые дни и дневные метрики (cd, trd)
    dt_start = pd.to_datetime(df_total['start_trade_date'])
    dt_end = pd.to_datetime(df_total['last_trade_date'])
    raw_days = (dt_end - dt_start).dt.days + 1
    df_total['days'] = (raw_days - ((raw_days // 7) * 2)).clip(lower=1)
    df_total['cd'] = (df_total['total_trades'] / df_total['days']).round(2)
    df_total['trd_per'] = (df_total['total_fee_per'] / df_total['days']).round(2)
    is_fut_db = 'FUT' in db_name.upper()
    # В history_positions записан закрытый объём позиции, поэтому на круг (вход + выход) умножаем лоты на 2
    df_total['total_fut_rub'] = [
        round(float(get_fut_fee(str(tkr))(float(res or 0.0), float(lots or 0.0) * 2.0)), 2)
        for tkr, res, lots in zip(df_total['ticker'], df_total['total_result'], df_total['total_lots'])
    ]

    rank_col = 'total_fut_rub' if is_fut_db else 'total_fee_per'
    agg_sort_col = 'avg_total_fut_rub' if is_fut_db else 'avg_total_fee_per'
    bot_sort_col = 'sum_fut_rub' if is_fut_db else 'sum_net_rub'

    df_total['rank'] = df_total.groupby('ticker')[rank_col].rank(method='min', ascending=False)

    # Удобный порядок колонок (тикер, тф, ранг, стратегия, метрики доходности, просадки, время, полное имя)
    ordered_cols = [
        'ticker', 'tf', 'rank', 'ws_name', 'ws_type',
        'total_trades', 'total_lots', 'cd',
        'total_per', 'total_fee_per', 'total_fut_rub', 'trd_per',
        'avgdd', 'maxdd', 'avgt', 'maxp',
        'win_rate', 'profit_factor',
        'total_result', 'total_fee', 'total_result_fee',
        'days', 'start_trade_date', 'last_trade_date', 'bot'
    ]
    df_total = df_total[[c for c in ordered_cols if c in df_total.columns]]
    df_total = df_total.sort_values(['ticker', rank_col], ascending=[True, False]).reset_index(drop=True)

    # 3. Агрегация по чистым именам стратегий (ws_name_agg — как в Optuna!)
    df_ws_name_agg = df_total.groupby('ws_name').agg(
        bots_count=('bot', 'nunique'),
        tickers_count=('ticker', 'nunique'),
        avg_rank=('rank', 'mean'),
        total_trades=('total_trades', 'sum'),
        avg_trades=('total_trades', 'mean'),
        avg_total_per=('total_per', 'mean'),
        avg_total_fee_per=('total_fee_per', 'mean'),
        avg_total_fut_rub=('total_fut_rub', 'mean'),
        avg_win_rate=('win_rate', 'mean'),
        avg_maxdd=('maxdd', 'mean'),
        sum_net_rub=('total_result_fee', 'sum'),
        sum_fut_rub=('total_fut_rub', 'sum'),
    ).reset_index()
    for col in (
        'avg_rank', 'avg_trades', 'avg_total_per', 'avg_total_fee_per',
        'avg_total_fut_rub', 'avg_win_rate', 'avg_maxdd', 'sum_net_rub', 'sum_fut_rub'
    ):
        df_ws_name_agg[col] = df_ws_name_agg[col].round(2)
    df_ws_name_agg = df_ws_name_agg.sort_values(agg_sort_col, ascending=False).reset_index(drop=True)

    # 4. Агрегация по типам стратегий (ws_type_agg: STE, PTE, WTE, UTE, LTE)
    df_ws_type_agg = df_total.groupby('ws_type').agg(
        bots_count=('bot', 'nunique'),
        avg_rank=('rank', 'mean'),
        total_trades=('total_trades', 'sum'),
        avg_total_fee_per=('total_fee_per', 'mean'),
        avg_total_fut_rub=('total_fut_rub', 'mean'),
        avg_win_rate=('win_rate', 'mean'),
        avg_maxdd=('maxdd', 'mean'),
        sum_net_rub=('total_result_fee', 'sum'),
        sum_fut_rub=('total_fut_rub', 'sum'),
    ).reset_index()
    for col in (
        'avg_rank', 'avg_total_fee_per', 'avg_total_fut_rub',
        'avg_win_rate', 'avg_maxdd', 'sum_net_rub', 'sum_fut_rub'
    ):
        df_ws_type_agg[col] = df_ws_type_agg[col].round(2)
    df_ws_type_agg = df_ws_type_agg.sort_values(agg_sort_col, ascending=False).reset_index(drop=True)

    # 5. Сводка по каждому экземпляру бота целиком (важно для парных роботов с 2 ногами)
    df_by_bot = df_total.groupby(['ws_name', 'bot', 'tf']).agg(
        tickers=('ticker', lambda x: ', '.join(sorted(set(x)))),
        total_trades=('total_trades', 'sum'),
        avg_total_fee_per=('total_fee_per', 'mean'),
        avg_total_fut_rub=('total_fut_rub', 'mean'),
        avg_win_rate=('win_rate', 'mean'),
        sum_result=('total_result', 'sum'),
        sum_fee=('total_fee', 'sum'),
        sum_net_rub=('total_result_fee', 'sum'),
        sum_fut_rub=('total_fut_rub', 'sum'),
    ).reset_index()
    for col in (
        'avg_total_fee_per', 'avg_total_fut_rub', 'avg_win_rate',
        'sum_result', 'sum_fee', 'sum_net_rub', 'sum_fut_rub'
    ):
        df_by_bot[col] = df_by_bot[col].round(2)
    df_by_bot = df_by_bot.sort_values(bot_sort_col, ascending=False).reset_index(drop=True)


    # === Сохранение в Excel с форматированием ===
    excel_path = os.path.join(output_folder, f"Total_{suffix}_{db_name}.xlsx")
    with pd.ExcelWriter(excel_path, engine='xlsxwriter') as writer:
        workbook = writer.book
        sheets = [
            ('total', df_total),
            ('ws_name_agg', df_ws_name_agg),
            ('ws_type_agg', df_ws_type_agg),
            ('by_bot_total', df_by_bot),
            ('open_positions', df_open),
        ]
        for sheet_name, df_sheet in sheets:
            df_sheet.to_excel(writer, sheet_name=sheet_name, index=True)
            ws = writer.sheets[sheet_name]
            ws.set_column(0, 0, 6)
            ws.freeze_panes(1, 1)
            _style_worksheet(ws, workbook, df_sheet, start_col=1)

    print(f"[OK] Excel-отчёт сохранён: {excel_path}", flush=True)

    # === Отрисовка графиков кумулятивного PnL ===
    if need_plots:
        plots_root = os.path.join(output_folder, f"plots_{db_name}_{suffix}")
        if os.path.exists(plots_root):
            shutil.rmtree(plots_root)
        os.makedirs(plots_root, exist_ok=True)

        query_trades = f"""
            SELECT
                r.name AS bot,
                t.name AS ticker,
                hp.close_timestamp,
                hp.result,
                hp.result_fee
            FROM history_positions hp
            JOIN robots r ON hp.robot_id = r.id
            JOIN tickers t ON hp.ticker_id = t.id
            {date_filter}
            ORDER BY hp.close_timestamp
        """
        df_trades = pd.read_sql_query(query_trades, conn, params=params)
        df_trades['close_timestamp'] = pd.to_datetime(df_trades['close_timestamp'])

        for (ticker, bot_name), grp in df_trades.groupby(['ticker', 'bot']):
            grp = grp.sort_values('close_timestamp')
            cum_raw = grp['result'].cumsum()
            cum_net = grp['result_fee'].cumsum()
            final_net = cum_net.iloc[-1]

            t_dir = os.path.join(plots_root, str(ticker))
            os.makedirs(t_dir, exist_ok=True)

            plt.figure(figsize=(12, 6))
            plt.plot(grp['close_timestamp'], cum_raw, linestyle='--', color='green', linewidth=2, label='Без комиссий')
            plt.plot(grp['close_timestamp'], cum_net, linestyle='-', color='blue', linewidth=2, label=f'С комиссиями ({final_net:+.3f})')
            plt.title(f"Кумулятивная доходность: {bot_name} ({ticker})")
            plt.xlabel('Дата')
            plt.ylabel('Доходность')
            plt.grid(True, alpha=0.3)
            plt.xticks(rotation=30)
            plt.legend()
            plt.tight_layout()

            safe_bot = bot_name.replace(':', '_').replace('/', '_')[:80]
            plt.savefig(os.path.join(t_dir, f"{ticker}_{final_net:+.3f}_{safe_bot}.png"), dpi=200)
            plt.close()

        print(f"[OK] Графики сохранены в: {plots_root}", flush=True)

    conn.close()


def run_full_report_for_db(db_path: str):
    if not os.path.exists(db_path):
        print(f"База данных не найдена: {db_path}", flush=True)
        return
    analyze_sim_db(db_path, period_mode='all', need_plots=False)
    analyze_sim_db(db_path, period_mode='14d', need_plots=False)
    analyze_sim_db(db_path, period_mode='last', need_plots=False)


if __name__ == '__main__':
    if len(sys.argv) >= 3:
        pc_name = sys.argv[1]
        profile_name = sys.argv[2]
        target_db = f"dbs/sim_{pc_name}_{profile_name}.db"
        run_full_report_for_db(target_db)
    else:
        folder = 'dbs'
        if os.path.exists(folder):
            for fname in os.listdir(folder):
                if fname.startswith('sim_') and fname.endswith('.db'):
                    run_full_report_for_db(os.path.join(folder, fname))


