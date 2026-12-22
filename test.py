from datetime import datetime
import time

from traders.cassandra.CassandraClient import CassandraClient

SLOT = "Cassandra:stock"
TICKER = "AFLT"

client = CassandraClient()
try:
    client.subscribe(SLOT, [TICKER])
    print("WS подключён:", client._ws_connected.is_set())
    print("Подписанные securityId:", sorted(client._ws_subscribed))
    print("Текущее время ПК:", datetime.now())

    for sec in range(1, 16):
        time.sleep(1.0)
        df = client.get_ticks(SLOT, TICKER, limit=10)
        print(f"[{sec:02d}с] тиков в буфере: {len(df)}")
        if not df.empty:
            print(df.tail(5))
            break
    else:
        print("За 15 сек тики не пришли (возможно, не было сделок или отвалился WS).")
finally:
    client.close()
