import sys
import time
from traders.online_sim_trader.sim_sgs import sim_pc_groups as pc_groups
from traders.online_sim_trader.sim_bot_on_ticker import sim_profiles
from traders.online_sim_trader.OnlineSimTrader import OnlineSimTrader

if __name__ == '__main__':
    pc_name = sys.argv[1] if len(sys.argv) > 1 else 'MAIN_TEST'
    profile_name = sys.argv[2] if len(sys.argv) > 2 else 'WEEKDAYS'
    cmd = sys.argv[3] if len(sys.argv) > 3 else 'run'
    verbose_orders = '--verbose' in sys.argv

    if pc_name not in pc_groups:
        raise ValueError(f"Группа ПК '{pc_name}' не найдена в sim_sgs.py. Доступные: {list(pc_groups.keys())}")
    if profile_name not in sim_profiles:
        raise ValueError(f"Профиль '{profile_name}' не найден в sim_bot_on_ticker.py. Доступные: {list(sim_profiles.keys())}")

    profile_cfg = sim_profiles[profile_name]
    db_path = f"dbs/sim_{pc_name}_{profile_name}.db"

    print(
        f"[run_online_sim] Инициализация: ПК='{pc_name}', Профиль='{profile_name}', "
        f"verbose={verbose_orders} (БД: {db_path})...",
        flush=True
    )

    trader = OnlineSimTrader(
        group_cfg=pc_groups[pc_name],
        single_bots_cfg=profile_cfg.get('single', {}),
        pair_bots_cfg=profile_cfg.get('pair', {}),
        db_path=db_path,
        fee_rate=0.0002,
        base_url='http://localhost:7777',
        candles_limit=201,
        close_on_time=True,
        verbose_orders=verbose_orders,
    )

    if cmd == 'close':
        print(f"[run_online_sim] Принудительное лимитное закрытие для {pc_name} ({profile_name})...", flush=True)
        trader.force_mode = -1
        while True:
            trader.run_once()
            cur = trader.db.conn.cursor()
            cur.execute("SELECT COUNT(*) FROM positions")
            open_cnt = cur.fetchone()[0]
            cur.close()
            if open_cnt == 0:
                break
            time.sleep(0.5)
        trader.db.close()
        print("[run_online_sim] Все виртуальные позиции полностью закрыты лимитками.", flush=True)
    else:
        print(f"[run_online_sim] >>> СИМУЛЯЦИЯ ЗАПУЩЕНА ({pc_name} | {profile_name}) <<<", flush=True)
        trader.run_forever(poll_interval=1.5)
