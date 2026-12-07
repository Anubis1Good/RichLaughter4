import os
import sqlite3
import shutil
import pandas as pd
import matplotlib.pyplot as plt


def analyze_sim_db(
    db_path: str = 'dbs/sim_MAIN_PC.db',
    output_folder: str = '_test_results/online_sim',
    n_days: int | None = None,
    need_plots: bool = True,
):
    if not os.path.exists(db_path):
        print(f"База данных не найдена: {db_path}")
        return

    os.makedirs(output_folder, exist_ok=True)
    db_name = os.path.splitext(os.path.basename(db_path))[0]
    suffix = f"last_{n_days}d" if n_days else "all_time"

    conn = sqlite3.connect(db_path)

    date_filter = ""
    params = ()
    if n_days is not None:
        date_filter = "WHERE hp.close_timestamp >= datetime('now', '-' || ? || ' days')"
        params = (str(n_days),)

    # 1. Детальная статистика в разрезе (робот + тикер)
    query_by_ticker = f"""
        SELECT
            r.id AS bot_id,
            r.granularity AS tf,
            r.name AS bot,
            t.name AS ticker,
            MIN(hp.open_timestamp) AS start_date,
            MAX(hp.close_timestamp) AS last_date,
            COUNT(*) AS trades,
            SUM(hp.amount) AS total_lots,
            ROUND(AVG(hp.close_price), 4) AS avg_price,
            ROUND(SUM(hp.result), 4) AS total_pnl,
            ROUND(SUM(hp.fee), 4) AS total_fee,
            ROUND(SUM(hp.result_fee), 4) AS net_pnl,
            ROUND(SUM(hp.result_fee) * 100.0 / NULLIF(AVG(hp.open_price * hp.amount), 0), 2) AS net_pnl_pct,
            ROUND(AVG(CASE WHEN hp.result_fee >= 0 THEN 1.0 ELSE 0.0 END) * 100, 2) AS win_rate,
            ROUND(MIN(hp.result_fee), 4) AS worst_trade,
            ROUND(MAX(hp.result_fee), 4) AS best_trade
        FROM history_positions hp
        JOIN robots r ON hp.robot_id = r.id
        JOIN tickers t ON hp.ticker_id = t.id
        {date_filter}
        GROUP BY r.id, r.name, t.name
        ORDER BY t.name, net_pnl DESC
    """
    df_by_ticker = pd.read_sql_query(query_by_ticker, conn, params=params)

    # 2. Сводная статистика по роботам целиком (особенно полезно для парных стратегий, где 2 ноги)
    query_by_bot = f"""
        SELECT
            r.id AS bot_id,
            r.granularity AS tf,
            r.name AS bot,
            GROUP_CONCAT(DISTINCT t.name) AS tickers,
            COUNT(*) AS trades,
            ROUND(SUM(hp.result), 4) AS total_pnl,
            ROUND(SUM(hp.fee), 4) AS total_fee,
            ROUND(SUM(hp.result_fee), 4) AS net_pnl,
            ROUND(AVG(CASE WHEN hp.result_fee >= 0 THEN 1.0 ELSE 0.0 END) * 100, 2) AS win_rate
        FROM history_positions hp
        JOIN robots r ON hp.robot_id = r.id
        JOIN tickers t ON hp.ticker_id = t.id
        {date_filter}
        GROUP BY r.id, r.name
        ORDER BY net_pnl DESC
    """
    df_by_bot = pd.read_sql_query(query_by_bot, conn, params=params)

    # 3. Текущие открытые виртуальные позиции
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

    if df_by_ticker.empty:
        print(f"[{db_name}] Пока нет закрытых виртуальных сделок за период ({suffix}).")
        conn.close()
        return

    # === Сохранение в Excel ===
    excel_path = os.path.join(output_folder, f"{db_name}_{suffix}.xlsx")
    with pd.ExcelWriter(excel_path, engine='xlsxwriter') as writer:
        sheets = [
            ('by_ticker', df_by_ticker),
            ('by_bot_total', df_by_bot),
            ('open_positions', df_open),
        ]
        workbook = writer.book
        neg_fmt = workbook.add_format({'bg_color': '#FFC7CE', 'font_color': '#9C0006'})

        for sheet_name, df_sheet in sheets:
            df_sheet.to_excel(writer, sheet_name=sheet_name, index=False)
            ws = writer.sheets[sheet_name]
            for i, col in enumerate(df_sheet.columns):
                width = min(max(df_sheet[col].astype(str).map(len).max(), len(col)) + 2, 55) if not df_sheet.empty else len(col) + 2
                ws.set_column(i, i, width)
                if col in ('total_pnl', 'net_pnl', 'net_pnl_pct', 'worst_trade') and not df_sheet.empty:
                    ws.conditional_format(1, i, len(df_sheet), i, {
                        'type': 'cell',
                        'criteria': 'less than',
                        'value': 0,
                        'format': neg_fmt,
                    })

    print(f"[OK] Excel-отчёт сохранён: {excel_path}")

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
            plt.plot(grp['close_timestamp'], cum_raw, linestyle='--', color='green', label='Gross PnL (без ком.)')
            plt.plot(grp['close_timestamp'], cum_net, linestyle='-', color='blue', label=f'Net PnL ({final_net:+.2f})')
            plt.title(f"{ticker} | {bot_name}")
            plt.xlabel('Время закрытия')
            plt.ylabel('Накопленный результат')
            plt.grid(True, alpha=0.3)
            plt.xticks(rotation=30)
            plt.legend()
            plt.tight_layout()

            safe_bot = bot_name.replace(':', '_').replace('/', '_')[:80]
            plt.savefig(os.path.join(t_dir, f"{ticker}_{final_net:+.2f}_{safe_bot}.png"), dpi=150)
            plt.close()

        print(f"[OK] Графики сохранены в: {plots_root}")

    conn.close()


if __name__ == '__main__':
    import sys
    if len(sys.argv) >= 3:
        pc_name = sys.argv[1]
        profile_name = sys.argv[2]
        target_db = f"dbs/sim_{pc_name}_{profile_name}.db"
        analyze_sim_db(target_db, n_days=None, need_plots=True)
    else:
        folder = 'dbs'
        if os.path.exists(folder):
            for fname in os.listdir(folder):
                if fname.startswith('sim_') and fname.endswith('.db'):
                    analyze_sim_db(os.path.join(folder, fname), n_days=None, need_plots=True)

