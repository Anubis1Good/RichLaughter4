import sys
from traders.cscalp_sdk_trader.CscalpClient import CscalpClient
from traders.online_sim_trader.sim_sgs import sim_pc_groups
from traders.online_sim_trader.db_storage import SimDBStorage


def force_close_all_market_x5(
    pc_name: str = 'MAIN_TEST',
    profile_name: str = 'WEEKDAYS',
    base_fee: float = 0.0002,
    fee_multiplier: float = 5.0,
    base_url: str = 'http://localhost:7777',
):
    db_path = f"dbs/sim_{pc_name}_{profile_name}.db"
    market_fee = base_fee * fee_multiplier
    db = SimDBStorage(db_path=db_path, fee_rate=market_fee)
    client = CscalpClient(base_url=base_url)

    ticker_to_slot = {}
    for slot, tickers_dict in sim_pc_groups.get(pc_name, {}).items():
        for ticker in tickers_dict:
            ticker_to_slot[ticker] = slot

    cur = db.conn.cursor()
    cur.execute('''
        SELECT p.robot_id, r.name, p.ticker_id, t.name, p.direction, p.amount, p.open_price
        FROM positions p
        JOIN robots r ON p.robot_id = r.id
        JOIN tickers t ON p.ticker_id = t.id
    ''')
    open_rows = cur.fetchall()
    cur.close()

    if not open_rows:
        print(f"[FORCE CLOSE] Открытых позиций в {db_path} нет.", flush=True)
        db.close()
        return

    print(f"[FORCE CLOSE] Закрываем {len(open_rows)} поз. в {db_path} по рынку (ком. x{fee_multiplier})...", flush=True)

    for robot_id, bot_name, ticker_id, ticker, direction, amount, open_price in open_rows:
        signed_pos = int(direction) * int(amount)
        close_side = 'SELL' if signed_pos > 0 else 'BUY'
        close_qty = abs(signed_pos)

        fill_price = float(open_price)
        slot = ticker_to_slot.get(ticker)
        if slot:
            try:
                bp = client.get_best_prices(slot, ticker)
                if close_side == 'SELL' and bp.get('bestBid', 0) > 0:
                    fill_price = float(bp['bestBid'])
                elif close_side == 'BUY' and bp.get('bestAsk', 0) > 0:
                    fill_price = float(bp['bestAsk'])
            except Exception as e:
                print(f"  [WARN] Нет стакана для {ticker} ({e}), закрываем по {fill_price}", flush=True)

        db.apply_fill(robot_id, ticker_id, close_side, close_qty, fill_price)
        print(f"  [CLOSED x5] {bot_name} | {ticker} | {close_side} {close_qty} @ {fill_price}", flush=True)

    db.close()
    print("[FORCE CLOSE] Все позиции принудительно закрыты.", flush=True)


if __name__ == '__main__':
    pc = sys.argv[1] if len(sys.argv) > 1 else 'MAIN_TEST'
    profile = sys.argv[2] if len(sys.argv) > 2 else 'WEEKDAYS'
    force_close_all_market_x5(pc_name=pc, profile_name=profile)
