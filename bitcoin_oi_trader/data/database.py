"""
SQLite database manager for storing time-series OI data
"""
import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import json
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings


class OIDatabase:
    """Manages SQLite database for OI time-series data"""

    def __init__(self, db_path: str = None):
        """Initialize database connection"""
        self.db_path = db_path or settings.DB_PATH
        self._ensure_directory()
        self.conn = None
        self.cursor = None
        self._connect()
        self._create_tables()

    def _ensure_directory(self):
        """Create data directory if it doesn't exist"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    def _connect(self):
        """Connect to SQLite database"""
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row  # Return rows as dictionaries
        self.cursor = self.conn.cursor()

    def _create_tables(self):
        """Create database tables if they don't exist"""

        # Table 1: OI Snapshots (time-series data)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS oi_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL,
                strike_price REAL NOT NULL,
                expiry_date DATE NOT NULL,
                call_oi REAL NOT NULL,
                put_oi REAL NOT NULL,
                call_oi_usd REAL DEFAULT 0,
                put_oi_usd REAL DEFAULT 0,
                call_volume REAL DEFAULT 0,
                put_volume REAL DEFAULT 0,
                underlying_price REAL,
                UNIQUE(timestamp, strike_price, expiry_date)
            )
        """)

        # Add USD columns if they don't exist (for existing databases)
        try:
            self.cursor.execute("ALTER TABLE oi_snapshots ADD COLUMN call_oi_usd REAL DEFAULT 0")
        except:
            pass
        try:
            self.cursor.execute("ALTER TABLE oi_snapshots ADD COLUMN put_oi_usd REAL DEFAULT 0")
        except:
            pass

        # Table 2: Aggregated OI metrics per timestamp
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS oi_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL UNIQUE,
                expiry_date DATE NOT NULL,
                total_call_oi REAL NOT NULL,
                total_put_oi REAL NOT NULL,
                put_call_ratio REAL NOT NULL,
                max_pain_strike REAL,
                underlying_price REAL,
                atm_strike REAL,
                total_call_volume REAL DEFAULT 0,
                total_put_volume REAL DEFAULT 0
            )
        """)

        # Table 3: OI changes (Delta OI)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS oi_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL,
                strike_price REAL NOT NULL,
                expiry_date DATE NOT NULL,
                timeframe VARCHAR(10) NOT NULL,
                call_oi_change REAL NOT NULL,
                put_oi_change REAL NOT NULL,
                call_oi_change_percent REAL,
                put_oi_change_percent REAL,
                UNIQUE(timestamp, strike_price, expiry_date, timeframe)
            )
        """)

        # Table 4: Trading signals
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL,
                signal_type VARCHAR(10) NOT NULL,
                confidence INTEGER NOT NULL,
                entry_price REAL,
                target_price REAL,
                stop_loss REAL,
                reason TEXT,
                metrics JSON,
                status VARCHAR(20) DEFAULT 'active'
            )
        """)

        # Table 5: Alerts/Notifications
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL,
                alert_type VARCHAR(50) NOT NULL,
                severity VARCHAR(20) NOT NULL,
                message TEXT NOT NULL,
                data JSON,
                notified BOOLEAN DEFAULT 0
            )
        """)

        # Create indexes for faster queries
        self.cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_oi_snapshots_timestamp
            ON oi_snapshots(timestamp DESC)
        """)
        self.cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_oi_snapshots_strike
            ON oi_snapshots(strike_price)
        """)
        self.cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_oi_metrics_timestamp
            ON oi_metrics(timestamp DESC)
        """)
        self.cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_signals_timestamp
            ON signals(timestamp DESC)
        """)

        self.conn.commit()

    # ========================================================================
    # INSERT METHODS
    # ========================================================================

    def insert_oi_snapshot(self, timestamp: datetime, strike_price: float,
                          expiry_date: str, call_oi: float, put_oi: float,
                          call_oi_usd: float = 0, put_oi_usd: float = 0,
                          call_volume: float = 0, put_volume: float = 0,
                          underlying_price: float = None):
        """Insert a single OI snapshot"""
        try:
            self.cursor.execute("""
                INSERT OR REPLACE INTO oi_snapshots
                (timestamp, strike_price, expiry_date, call_oi, put_oi,
                 call_oi_usd, put_oi_usd, call_volume, put_volume, underlying_price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (timestamp, strike_price, expiry_date, call_oi, put_oi,
                  call_oi_usd, put_oi_usd, call_volume, put_volume, underlying_price))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error inserting OI snapshot: {e}")
            return False

    def insert_oi_snapshots_bulk(self, snapshots: List[Dict]):
        """Insert multiple OI snapshots efficiently"""
        try:
            data = [(
                s['timestamp'], s['strike_price'], s['expiry_date'],
                s['call_oi'], s['put_oi'], s.get('call_oi_usd', 0),
                s.get('put_oi_usd', 0), s.get('call_volume', 0),
                s.get('put_volume', 0), s.get('underlying_price')
            ) for s in snapshots]

            self.cursor.executemany("""
                INSERT OR REPLACE INTO oi_snapshots
                (timestamp, strike_price, expiry_date, call_oi, put_oi,
                 call_oi_usd, put_oi_usd, call_volume, put_volume, underlying_price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, data)
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error bulk inserting OI snapshots: {e}")
            return False

    def insert_oi_metrics(self, timestamp: datetime, expiry_date: str,
                         total_call_oi: float, total_put_oi: float,
                         put_call_ratio: float, max_pain_strike: float = None,
                         underlying_price: float = None, atm_strike: float = None,
                         total_call_volume: float = 0, total_put_volume: float = 0):
        """Insert aggregated OI metrics"""
        try:
            self.cursor.execute("""
                INSERT OR REPLACE INTO oi_metrics
                (timestamp, expiry_date, total_call_oi, total_put_oi,
                 put_call_ratio, max_pain_strike, underlying_price, atm_strike,
                 total_call_volume, total_put_volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (timestamp, expiry_date, total_call_oi, total_put_oi,
                  put_call_ratio, max_pain_strike, underlying_price, atm_strike,
                  total_call_volume, total_put_volume))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error inserting OI metrics: {e}")
            return False

    def insert_oi_changes(self, timestamp: datetime, strike_price: float,
                         expiry_date: str, timeframe: str,
                         call_oi_change: float, put_oi_change: float,
                         call_oi_change_percent: float = None,
                         put_oi_change_percent: float = None):
        """Insert OI change data"""
        try:
            self.cursor.execute("""
                INSERT OR REPLACE INTO oi_changes
                (timestamp, strike_price, expiry_date, timeframe,
                 call_oi_change, put_oi_change, call_oi_change_percent,
                 put_oi_change_percent)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (timestamp, strike_price, expiry_date, timeframe,
                  call_oi_change, put_oi_change, call_oi_change_percent,
                  put_oi_change_percent))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error inserting OI changes: {e}")
            return False

    def insert_signal(self, timestamp: datetime, signal_type: str,
                     confidence: int, entry_price: float = None,
                     target_price: float = None, stop_loss: float = None,
                     reason: str = None, metrics: Dict = None):
        """Insert a trading signal"""
        try:
            self.cursor.execute("""
                INSERT INTO signals
                (timestamp, signal_type, confidence, entry_price,
                 target_price, stop_loss, reason, metrics)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (timestamp, signal_type, confidence, entry_price,
                  target_price, stop_loss, reason, json.dumps(metrics)))
            self.conn.commit()
            return self.cursor.lastrowid
        except Exception as e:
            print(f"Error inserting signal: {e}")
            return None

    def insert_alert(self, timestamp: datetime, alert_type: str,
                    severity: str, message: str, data: Dict = None):
        """Insert an alert"""
        try:
            self.cursor.execute("""
                INSERT INTO alerts
                (timestamp, alert_type, severity, message, data)
                VALUES (?, ?, ?, ?, ?)
            """, (timestamp, alert_type, severity, message, json.dumps(data)))
            self.conn.commit()
            return self.cursor.lastrowid
        except Exception as e:
            print(f"Error inserting alert: {e}")
            return None

    # ========================================================================
    # QUERY METHODS
    # ========================================================================

    def get_latest_oi_snapshot(self, expiry_date: str = None) -> List[Dict]:
        """Get the most recent OI snapshot"""
        query = """
            SELECT * FROM oi_snapshots
            WHERE timestamp = (SELECT MAX(timestamp) FROM oi_snapshots)
        """
        if expiry_date:
            query += f" AND expiry_date = '{expiry_date}'"

        self.cursor.execute(query)
        return [dict(row) for row in self.cursor.fetchall()]

    def get_oi_snapshot_at_time(self, timestamp: datetime,
                                expiry_date: str = None) -> List[Dict]:
        """Get OI snapshot at a specific timestamp"""
        query = "SELECT * FROM oi_snapshots WHERE timestamp = ?"
        params = [timestamp]

        if expiry_date:
            query += " AND expiry_date = ?"
            params.append(expiry_date)

        self.cursor.execute(query, params)
        return [dict(row) for row in self.cursor.fetchall()]

    def _get_closest_snapshot(self, target_time: datetime,
                              expiry_date: str = None,
                              tolerance_minutes: int = 5) -> List[Dict]:
        """Get OI snapshot closest to target time (within tolerance)"""
        # Calculate time range
        min_time = target_time - timedelta(minutes=tolerance_minutes)
        max_time = target_time + timedelta(minutes=tolerance_minutes)

        # Find closest timestamp
        query = """
            SELECT DISTINCT timestamp
            FROM oi_snapshots
            WHERE timestamp BETWEEN ? AND ?
        """
        params = [min_time, max_time]

        if expiry_date:
            query += " AND expiry_date = ?"
            params.append(expiry_date)

        query += " ORDER BY ABS(julianday(timestamp) - julianday(?)) LIMIT 1"
        params.append(target_time)

        self.cursor.execute(query, params)
        result = self.cursor.fetchone()

        if not result:
            return []

        # Get snapshot at that closest time
        closest_time = result[0]
        return self.get_oi_snapshot_at_time(closest_time, expiry_date)

    def get_oi_history(self, strike_price: float, expiry_date: str,
                      hours_back: int = 24) -> List[Dict]:
        """Get OI history for a specific strike"""
        cutoff = datetime.now() - timedelta(hours=hours_back)
        self.cursor.execute("""
            SELECT * FROM oi_snapshots
            WHERE strike_price = ? AND expiry_date = ? AND timestamp >= ?
            ORDER BY timestamp ASC
        """, (strike_price, expiry_date, cutoff))
        return [dict(row) for row in self.cursor.fetchall()]

    def get_latest_metrics(self) -> Optional[Dict]:
        """Get the most recent aggregated metrics"""
        self.cursor.execute("""
            SELECT * FROM oi_metrics
            ORDER BY timestamp DESC LIMIT 1
        """)
        row = self.cursor.fetchone()
        return dict(row) if row else None

    def get_metrics_history(self, hours_back: int = 24) -> List[Dict]:
        """Get historical metrics"""
        cutoff = datetime.now() - timedelta(hours=hours_back)
        self.cursor.execute("""
            SELECT * FROM oi_metrics
            WHERE timestamp >= ?
            ORDER BY timestamp ASC
        """, (cutoff,))
        return [dict(row) for row in self.cursor.fetchall()]

    def get_oi_changes(self, timeframe: str, limit: int = 100) -> List[Dict]:
        """Get recent OI changes for a timeframe"""
        self.cursor.execute("""
            SELECT * FROM oi_changes
            WHERE timeframe = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (timeframe, limit))
        return [dict(row) for row in self.cursor.fetchall()]

    def get_recent_signals(self, limit: int = 10) -> List[Dict]:
        """Get recent trading signals"""
        self.cursor.execute("""
            SELECT * FROM signals
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))
        results = [dict(row) for row in self.cursor.fetchall()]
        # Parse JSON metrics
        for r in results:
            if r.get('metrics'):
                r['metrics'] = json.loads(r['metrics'])
        return results

    def get_unnotified_alerts(self) -> List[Dict]:
        """Get alerts that haven't been sent yet"""
        self.cursor.execute("""
            SELECT * FROM alerts
            WHERE notified = 0
            ORDER BY timestamp DESC
        """)
        results = [dict(row) for row in self.cursor.fetchall()]
        # Parse JSON data
        for r in results:
            if r.get('data'):
                r['data'] = json.loads(r['data'])
        return results

    def mark_alert_notified(self, alert_id: int):
        """Mark an alert as notified"""
        self.cursor.execute("""
            UPDATE alerts SET notified = 1 WHERE id = ?
        """, (alert_id,))
        self.conn.commit()

    # ========================================================================
    # ANALYTICS QUERIES
    # ========================================================================

    def get_top_oi_strikes(self, expiry_date: str, option_type: str = 'both',
                          limit: int = 5) -> List[Dict]:
        """Get strikes with highest OI"""
        latest = self.get_latest_oi_snapshot(expiry_date)

        if option_type == 'call':
            sorted_data = sorted(latest, key=lambda x: x['call_oi'], reverse=True)
        elif option_type == 'put':
            sorted_data = sorted(latest, key=lambda x: x['put_oi'], reverse=True)
        else:  # both
            sorted_data = sorted(latest, key=lambda x: x['call_oi'] + x['put_oi'], reverse=True)

        return sorted_data[:limit]

    def calculate_oi_change(self, current_time: datetime, lookback_minutes: int,
                           expiry_date: str) -> List[Dict]:
        """Calculate OI changes over a lookback period"""
        past_time = current_time - timedelta(minutes=lookback_minutes)

        # Get current snapshot (exact match)
        current = self.get_oi_snapshot_at_time(current_time, expiry_date)

        # Get closest past snapshot (within +/- 5 minutes of target)
        past = self._get_closest_snapshot(past_time, expiry_date, tolerance_minutes=5)

        # Create lookup dict for past data
        past_dict = {row['strike_price']: row for row in past}

        changes = []
        for curr_row in current:
            strike = curr_row['strike_price']
            if strike in past_dict:
                past_row = past_dict[strike]

                call_change = curr_row['call_oi'] - past_row['call_oi']
                put_change = curr_row['put_oi'] - past_row['put_oi']

                call_pct = (call_change / past_row['call_oi'] * 100) if past_row['call_oi'] > 0 else 0
                put_pct = (put_change / past_row['put_oi'] * 100) if past_row['put_oi'] > 0 else 0

                changes.append({
                    'strike_price': strike,
                    'call_oi_change': call_change,
                    'put_oi_change': put_change,
                    'call_oi_change_percent': call_pct,
                    'put_oi_change_percent': put_pct,
                    'current_call_oi': curr_row['call_oi'],
                    'current_put_oi': curr_row['put_oi']
                })

        return changes

    # ========================================================================
    # MAINTENANCE
    # ========================================================================

    def cleanup_old_data(self, days_to_keep: int = None):
        """Remove data older than specified days"""
        days = days_to_keep or settings.DB_RETENTION_DAYS
        cutoff = datetime.now() - timedelta(days=days)

        tables = ['oi_snapshots', 'oi_metrics', 'oi_changes', 'signals', 'alerts']
        for table in tables:
            self.cursor.execute(f"""
                DELETE FROM {table} WHERE timestamp < ?
            """, (cutoff,))

        self.conn.commit()
        print(f"Cleaned up data older than {days} days")

    def get_database_stats(self) -> Dict:
        """Get database statistics"""
        stats = {}
        tables = ['oi_snapshots', 'oi_metrics', 'oi_changes', 'signals', 'alerts']

        for table in tables:
            self.cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
            stats[f"{table}_count"] = self.cursor.fetchone()[0]

        # Database file size
        if os.path.exists(self.db_path):
            stats['db_size_mb'] = os.path.getsize(self.db_path) / (1024 * 1024)

        return stats

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
