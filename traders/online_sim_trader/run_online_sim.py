import sys
import time
from traders.online_sim_trader.sim_sgs import sim_pc_groups as pc_groups
from traders.online_sim_trader.sim_bot_on_ticker import sim_profiles
from traders.online_sim_trader.OnlineSimTrader import OnlineSimTrader

if __name__ == '__main__':
    positional = [a for a in sys.argv[1:] if not a.startswith('--')]
    pc_name = positional[0] if len(positional) > 0 else 'MAIN_TEST'
    profile_name = positional[1] if len(positional) > 1 else 'WEEKDAYS'
    cmd = positional[2] if len(positional) > 2 else 'run'
    verbose_orders = '--verbose' in sys.argv

    data_source = 'cscalp'
    for arg in sys.argv[1:]:
        if arg.startswith('--source='):
            data_source = arg.split('=', 1)[1].strip().lower()

    if pc_name not in pc_groups:
        raise ValueError(f"Группа ПК '{pc_name}' не найдена в sim_sgs.py. Доступные: {list(pc_groups.keys())}")
    if profile_name not in sim_profiles:
        raise ValueError(f"Профиль '{profile_name}' не найден в sim_bot_on_ticker.py. Доступные: {list(sim_profiles.keys())}")

    profile_cfg = sim_profiles[profile_name]
    db_path = f"dbs/sim_{pc_name}_{profile_name}.db"

    print(
        f"[run_online_sim] Инициализация: ПК='{pc_name}', Профиль='{profile_name}', "
        f"source='{data_source}', verbose={verbose_orders} (БД: {db_path})...",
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
        data_source=data_source,
    )

    if cmd == 'close':
        print(f"[run_online_sim] Принудительное лимитное закрытие для {pc_name} ({profile_name})...", flush=True)
        trader.force_mode = -1
        try:
            while True:
                trader.run_once()
                cur = trader.db.conn.cursor()
                cur.execute("SELECT COUNT(*) FROM positions")
                open_cnt = cur.fetchone()[0]
                cur.close()
                if open_cnt == 0:
                    break
                time.sleep(0.5)
        finally:
            if hasattr(trader.client, 'close'):
                trader.client.close()
            trader.db.close()
        print("[run_online_sim] Все виртуальные позиции полностью закрыты лимитками.", flush=True)
    else:
        print(f"[run_online_sim] >>> СИМУЛЯЦИЯ ЗАПУЩЕНА ({pc_name} | {profile_name} | {data_source}) <<<", flush=True)
        trader.run_forever(poll_interval=5)
