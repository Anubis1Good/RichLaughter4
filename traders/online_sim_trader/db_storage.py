import os
import sqlite3
from datetime import datetime
from typing import Dict, Any


def normalize_market_prefix(slot: str) -> str:
    """Нормализует имя слота (например, 'LiteInvest:stockLI') в короткий префикс: stock, fut или curr."""
    low = (slot or '').lower()
    if any(k in low for k in ('forts', 'fut')):
        return 'fut'
    if any(k in low for k in ('curr', 'fx')):
        return 'curr'
    return 'stock'


class SimDBStorage:
    """
    SQLite-хранилище виртуальных позиций и истории закрытых сделок.
    Активные заявки в БД не пишутся — живут только в RAM.
    """

    def __init__(self, db_path: str = 'dbs/sim_cs.db', fee_rate: float = 0.0002):
        self.db_path = db_path
        self.fee_rate = fee_rate
        os.makedirs(os.path.dirname(db_path) or '.', exist_ok=True)

        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA cache_size=-10000")
        self._init_db()

    def close(self):
        if hasattr(self, 'conn') and self.conn:
            self.conn.close()

    def _migrate_robot_prefixes(self, cur: sqlite3.Cursor) -> None:
        """Одноразово переименовывает старые префиксы слотов в stock_ / fut_ / curr_ без потери robot_id."""
        cur.execute("SELECT id, name FROM robots WHERE name LIKE '%:%' OR name LIKE 'LiteInvest_%' OR name LIKE 'TradeSystem_%' OR name LIKE 'Cassandra_%'")
        rows = cur.fetchall()
        for r_id, old_name in rows:
            parts = old_name.split('_', 2)
            if len(parts) < 3:
                continue
            prefix_candidate = f"{parts[0]}_{parts[1]}"
            new_prefix = normalize_market_prefix(prefix_candidate)
            new_name = f"{new_prefix}_{parts[2]}"
            if new_name != old_name:
                cur.execute("SELECT id FROM robots WHERE name = ?", (new_name,))
                if cur.fetchone() is None:
                    cur.execute("UPDATE robots SET name = ? WHERE id = ?", (new_name, r_id))

    def _init_db(self):
        cur = self.conn.cursor()
        try:
            cur.execute('''
            CREATE TABLE IF NOT EXISTS robots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                granularity TEXT NOT NULL DEFAULT '5'
            )
            ''')
            cur.execute('''
            CREATE TABLE IF NOT EXISTS tickers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            )
            ''')
            cur.execute('''
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                robot_id INTEGER NOT NULL,
                ticker_id INTEGER NOT NULL,
                open_timestamp DATETIME NOT NULL,
                direction INTEGER NOT NULL,
                amount INTEGER NOT NULL DEFAULT 1,
                open_price REAL NOT NULL,
                UNIQUE(robot_id, ticker_id),
                FOREIGN KEY (robot_id) REFERENCES robots(id),
                FOREIGN KEY (ticker_id) REFERENCES tickers(id)
            )
            ''')
            cur.execute('''
            CREATE TABLE IF NOT EXISTS history_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                robot_id INTEGER NOT NULL,
                ticker_id INTEGER NOT NULL,
                open_timestamp DATETIME NOT NULL,
                direction INTEGER NOT NULL,
                amount INTEGER NOT NULL DEFAULT 1,
                open_price REAL NOT NULL,
                close_timestamp DATETIME NOT NULL,
                close_price REAL NOT NULL,
                fee REAL DEFAULT 0,
                result REAL GENERATED ALWAYS AS ((close_price - open_price) * direction * amount) STORED,
                result_fee REAL GENERATED ALWAYS AS (result - fee) STORED,
                FOREIGN KEY (robot_id) REFERENCES robots(id),
                FOREIGN KEY (ticker_id) REFERENCES tickers(id)
            )
            ''')
            cur.execute('CREATE INDEX IF NOT EXISTS idx_positions_robot_ticker ON positions(robot_id, ticker_id)')
            cur.execute('CREATE INDEX IF NOT EXISTS idx_history_robot_ticker_time ON history_positions(robot_id, ticker_id, open_timestamp)')
            self._migrate_robot_prefixes(cur)
            self.conn.commit()
        finally:
            cur.close()

    def get_or_create_robot(self, name: str, granularity: int) -> int:
        cur = self.conn.cursor()
        try:
            cur.execute('SELECT id FROM robots WHERE name = ?', (name,))
            row = cur.fetchone()
            if row:
                return int(row[0])

            cur.execute('INSERT INTO robots (name, granularity) VALUES (?, ?)', (name, str(granularity)))
            self.conn.commit()
            return int(cur.lastrowid)
        finally:
            cur.close()

    def get_or_create_ticker(self, ticker: str) -> int:
        cur = self.conn.cursor()
        try:
            cur.execute('INSERT OR IGNORE INTO tickers (name) VALUES (?)', (ticker,))
            self.conn.commit()
            cur.execute('SELECT id FROM tickers WHERE name = ?', (ticker,))
            return int(cur.fetchone()[0])
        finally:
            cur.close()

    def get_open_position(self, robot_id: int, ticker_id: int) -> Dict[str, Any]:
        """Возвращает текущую открытую позицию из БД: {'amount': signed_int, 'avgPrice': float, 'open_timestamp': str}."""
        cur = self.conn.cursor()
        try:
            cur.execute(
                'SELECT direction, amount, open_price, open_timestamp FROM positions WHERE robot_id = ? AND ticker_id = ?',
                (robot_id, ticker_id),
            )
            row = cur.fetchone()
            if not row:
                return {'amount': 0, 'avgPrice': 0.0, 'open_timestamp': None}
            direction, abs_amount, open_price, open_ts = row
            return {
                'amount': int(direction) * int(abs_amount),
                'avgPrice': float(open_price),
                'open_timestamp': open_ts,
            }
        finally:
            cur.close()

    def apply_fill(self, robot_id: int, ticker_id: int, side: str, fill_qty: int, fill_price: float) -> int:
        """
        Обрабатывает исполнение виртуальной лимитки (полное или частичное):
        - наращивает позицию с пересчётом средней цены;
        - либо закрывает (частично/полностью) в history_positions;
        - либо переворачивает позицию через 0.
        Возвращает новую подписанную позицию (signed amount).
        """
        if fill_qty <= 0:
            return self.get_open_position(robot_id, ticker_id)['amount']

        delta_signed = fill_qty if side == 'BUY' else -fill_qty
        cur = self.conn.cursor()
        now_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

        try:
            cur.execute(
                'SELECT direction, amount, open_price, open_timestamp FROM positions WHERE robot_id = ? AND ticker_id = ?',
                (robot_id, ticker_id),
            )
            row = cur.fetchone()

            if not row:
                # Открываем новую позицию с нуля
                new_dir = 1 if delta_signed > 0 else -1
                new_abs = abs(delta_signed)
                cur.execute(
                    'INSERT INTO positions (robot_id, ticker_id, open_timestamp, direction, amount, open_price) VALUES (?, ?, ?, ?, ?, ?)',
                    (robot_id, ticker_id, now_ts, new_dir, new_abs, fill_price),
                )
                self.conn.commit()
                return delta_signed

            cur_dir, cur_abs, cur_price, open_ts = int(row[0]), int(row[1]), float(row[2]), row[3]
            cur_signed = cur_dir * cur_abs

            # 1. Добор позиции в ту же сторону (усреднение / пирамидинг)
            if (cur_signed > 0 and delta_signed > 0) or (cur_signed < 0 and delta_signed < 0):
                new_abs = cur_abs + fill_qty
                new_avg_price = (cur_price * cur_abs + fill_price * fill_qty) / new_abs
                cur.execute(
                    'UPDATE positions SET amount = ?, open_price = ? WHERE robot_id = ? AND ticker_id = ?',
                    (new_abs, new_avg_price, robot_id, ticker_id),
                )
                self.conn.commit()
                return cur_signed + delta_signed

            # 2. Закрытие (частичное, полное или с переворотом)
            closed_qty = min(cur_abs, fill_qty)
            fee_val = self.fee_rate * (cur_price + fill_price) * closed_qty

            cur.execute('''
                INSERT INTO history_positions
                (robot_id, ticker_id, open_timestamp, direction, amount, open_price, close_timestamp, close_price, fee)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (robot_id, ticker_id, open_ts, cur_dir, closed_qty, cur_price, now_ts, fill_price, fee_val))

            rem_existing = cur_abs - closed_qty
            rem_new = fill_qty - closed_qty

            if rem_existing > 0:
                # Частично закрыли текущую позицию
                cur.execute(
                    'UPDATE positions SET amount = ? WHERE robot_id = ? AND ticker_id = ?',
                    (rem_existing, robot_id, ticker_id),
                )
                new_signed = cur_dir * rem_existing
            elif rem_new > 0:
                # Перевернулись в противоположную сторону
                new_dir = 1 if delta_signed > 0 else -1
                cur.execute(
                    'UPDATE positions SET open_timestamp = ?, direction = ?, amount = ?, open_price = ? WHERE robot_id = ? AND ticker_id = ?',
                    (now_ts, new_dir, rem_new, fill_price, robot_id, ticker_id),
                )
                new_signed = new_dir * rem_new
            else:
                # Закрылись ровно в 0
                cur.execute('DELETE FROM positions WHERE robot_id = ? AND ticker_id = ?', (robot_id, ticker_id))
                new_signed = 0

            self.conn.commit()
            return new_signed
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()
