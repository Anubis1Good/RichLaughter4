import sys
from time import sleep
from traders.cscalp_sdk_trader.sgs import pc_groups
from traders.online_sim_trader.sim_bot_on_ticker import sim_bots_single, sim_bots_pair
from traders.online_sim_trader.OnlineSimTrader import OnlineSimTrader

if __name__ == '__main__':
    pc_name = sys.argv[1] if len(sys.argv) > 1 else 'MAIN_PC'
    cmd = sys.argv[2] if len(sys.argv) > 2 else 'run'

    if pc_name not in pc_groups:
        raise ValueError(f"Группа '{pc_name}' не найдена в sgs.py. Доступные: {list(pc_groups.keys())}")

    trader = OnlineSimTrader(
        group_cfg=pc_groups[pc_name],
        single_bots_cfg=sim_bots_single,
        pair_bots_cfg=sim_bots_pair,
        db_path=f"dbs/sim_{pc_name}.db",
        fee_rate=0.0002,
        base_url='http://localhost:7777',
        candles_limit=201,
        close_on_time=True,
    )

    if cmd == 'close':
        print(f"[run_online_sim] Принудительное лимитное закрытие всех позиций для {pc_name}...")
        trader.force_mode = -1
        while True:
            trader.run_once()
            # Проверяем, остались ли открытые позиции в базе
            cur = trader.db.conn.cursor()
            cur.execute("SELECT COUNT(*) FROM positions")
            open_cnt = cur.fetchone()[0]
            cur.close()
            if open_cnt == 0:
                break
            sleep(0.5)
        trader.db.close()
        print("[run_online_sim] Все виртуальные позиции полностью закрыты лимитками.")
    else:
        trader.run_forever(poll_interval=0.5)
