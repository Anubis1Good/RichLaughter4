import os
import sys
import sqlite3
from typing import Set

from traders.online_sim_trader.db_storage import normalize_market_prefix
from traders.online_sim_trader.sim_sgs import sim_pc_groups
from traders.online_sim_trader.sim_bot_on_ticker import sim_profiles


def _format_bot_name(tf: int, te_cls, params: tuple, suffix: str = '') -> str:
    params_str = '_'.join(str(p) for p in params)
    base = f"{tf}_{te_cls.__name__}_{params_str}" if params_str else f"{tf}_{te_cls.__name__}"
    return f"{base}_{suffix}" if suffix else base


def get_expected_bot_names(pc_name: str, profile_name: str) -> Set[str]:
    """Собирает множество всех актуальных имён роботов из sim_sgs.py и sim_bot_on_ticker.py."""
    group_cfg = sim_pc_groups.get(pc_name, {})
    profile_cfg = sim_profiles.get(profile_name, {})
    single_cfg = profile_cfg.get('single', {})
    pair_cfg = profile_cfg.get('pair', {})

    # Сопоставляем (slot, ticker) -> tf
    ticker_tf = {}
    for slot, tickers_dict in group_cfg.items():
        for ticker, cfg in tickers_dict.items():
            tf = int(cfg[1]) if isinstance(cfg, (tuple, list)) else 5
            ticker_tf[(slot, ticker)] = tf

    expected_names: Set[str] = set()

    # 1. Одиночные роботы
    for slot, tickers_map in single_cfg.items():
        safe_slot = normalize_market_prefix(slot)
        for ticker, strategies_list in tickers_map.items():
            tf = ticker_tf.get((slot, ticker))
            if tf is None:
                continue
            for te_cls, params, _ in strategies_list:
                bot_name = f"{safe_slot}_{_format_bot_name(tf, te_cls, params)}"
                expected_names.add(bot_name)

    # 2. Парные роботы
    for slot, pairs_list in pair_cfg.items():
        safe_slot = normalize_market_prefix(slot)
        for pair_key, tickers_lots, tf, (te_cls, params, _) in pairs_list:
            if all((slot, t) in ticker_tf for t in tickers_lots):
                bot_name = f"{safe_slot}_{_format_bot_name(int(tf), te_cls, params, suffix=pair_key)}"
                expected_names.add(bot_name)

    return expected_names


def clean_unused_robots(pc_name: str = 'MAIN_TEST', profile_name: str = 'WEEKDAYS', dry_run: bool = False):
    db_path = f"dbs/sim_{pc_name}_{profile_name}.db"
    if not os.path.exists(db_path):
        print(f"[CLEAN DB] База данных не найдена: {db_path}", flush=True)
        return

    expected_names = get_expected_bot_names(pc_name, profile_name)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("SELECT id, name FROM robots")
    db_robots = cur.fetchall()

    to_delete = [(r_id, r_name) for r_id, r_name in db_robots if r_name not in expected_names]

    if not to_delete:
        print(f"[CLEAN DB] В {db_path} нет лишних роботов (все {len(db_robots)} актуальны).", flush=True)
        cur.close()
        conn.close()
        return

    print(f"[CLEAN DB] Найдено устаревших роботов в {db_path}: {len(to_delete)} из {len(db_robots)}", flush=True)

    for r_id, r_name in to_delete:
        cur.execute("SELECT COUNT(*) FROM history_positions WHERE robot_id = ?", (r_id,))
        hist_cnt = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM positions WHERE robot_id = ?", (r_id,))
        open_cnt = cur.fetchone()[0]

        if dry_run:
            print(f"  [DRY-RUN] Будет удалён: id={r_id} | {r_name} (закрытых сделок: {hist_cnt}, открытых: {open_cnt})", flush=True)
        else:
            cur.execute("DELETE FROM positions WHERE robot_id = ?", (r_id,))
            cur.execute("DELETE FROM history_positions WHERE robot_id = ?", (r_id,))
            cur.execute("DELETE FROM robots WHERE id = ?", (r_id,))
            print(f"  [DELETED] id={r_id} | {r_name} (удалено закрытых: {hist_cnt}, открытых: {open_cnt})", flush=True)

    if not dry_run:
        conn.commit()
        cur.execute("VACUUM")
        print(f"[CLEAN DB] База {db_path} успешно очищена и сжата.", flush=True)

    cur.close()
    conn.close()


if __name__ == '__main__':
    pc = sys.argv[1] if len(sys.argv) > 1 else 'MAIN_TEST'
    profile = sys.argv[2] if len(sys.argv) > 2 else 'WEEKDAYS'
    is_dry = '--dry-run' in sys.argv
    clean_unused_robots(pc_name=pc, profile_name=profile, dry_run=is_dry)
