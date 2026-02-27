"""
Storage layer - handles saving and retrieving data.
Uses SQLite which is built into Python (no installation needed!).
"""

import sqlite3
import json
import time
import threading

from config import DATABASE_PATH


class Database:
    """
    Simple database manager using SQLite.
    SQLite stores data in a single file on your computer.
    """
    
    def __init__(self, db_path=DATABASE_PATH):
        self.db_path = db_path
        self.local = threading.local()
        self._create_tables()
    
    def _get_connection(self):
        """Get a database connection for the current thread."""
        if not hasattr(self.local, 'connection') or self.local.connection is None:
            self.local.connection = sqlite3.connect(self.db_path)
            self.local.connection.row_factory = sqlite3.Row
        return self.local.connection
    
    def _create_tables(self):
        """Create database tables if they don't exist."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Table 1: Store all notification events
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notification_events (
                event_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                channel TEXT NOT NULL,
                source TEXT NOT NULL,
                title TEXT,
                message TEXT,
                priority_hint TEXT,
                timestamp REAL NOT NULL,
                expires_at REAL,
                dedupe_key TEXT,
                metadata TEXT,
                computed_hash TEXT,
                received_at REAL NOT NULL
            )
        """)
        
        # Table 2: Store all decisions (audit log)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS decision_audit_log (
                decision_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                reason_code TEXT NOT NULL,
                reason_detail TEXT NOT NULL,
                effective_priority TEXT NOT NULL,
                pipeline_trace TEXT,
                processing_time_ms REAL,
                fallback_used INTEGER DEFAULT 0,
                decided_at REAL NOT NULL
            )
        """)
        
        # Table 3: Store deferred notifications
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS deferred_notifications (
                defer_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                reason_code TEXT NOT NULL,
                scheduled_at REAL NOT NULL,
                expires_at REAL,
                status TEXT DEFAULT 'PENDING',
                created_at REAL NOT NULL
            )
        """)
        
        # Table 4: Notification history (for rate limiting & fatigue checks)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notification_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                channel TEXT NOT NULL,
                sent_at REAL NOT NULL,
                event_id TEXT NOT NULL
            )
        """)
        
        conn.commit()
        conn.close()
        print("✅ Database tables created successfully!")
    
    # ========== SAVE OPERATIONS ==========
    
    def save_event(self, event, computed_hash):
        """Save an incoming notification event."""
        conn = self._get_connection()
        conn.execute(
            """INSERT OR REPLACE INTO notification_events 
               (event_id, user_id, event_type, channel, source, title, message,
                priority_hint, timestamp, expires_at, dedupe_key, metadata,
                computed_hash, received_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.event_id, event.user_id, event.event_type, event.channel,
                event.source, event.title, event.message, event.priority_hint,
                event.timestamp, event.expires_at, event.dedupe_key,
                json.dumps(event.metadata), computed_hash, event.received_at
            )
        )
        conn.commit()
    
    def save_decision(self, decision):
        """Save a decision to the audit log."""
        import uuid
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO decision_audit_log
               (decision_id, event_id, user_id, decision, reason_code,
                reason_detail, effective_priority, pipeline_trace,
                processing_time_ms, fallback_used, decided_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()), decision.event_id, decision.user_id,
                decision.action, decision.reason_code, decision.reason_detail,
                decision.effective_priority, json.dumps(decision.pipeline_trace),
                decision.processing_time_ms, 1 if decision.fallback_used else 0,
                time.time()
            )
        )
        conn.commit()
    
    def save_to_history(self, user_id, event_type, channel, event_id):
        """Record that a notification was sent (for rate limiting)."""
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO notification_history 
               (user_id, event_type, channel, sent_at, event_id)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, event_type, channel, time.time(), event_id)
        )
        conn.commit()
    
    def save_deferred(self, event_id, user_id, reason_code, scheduled_at, expires_at):
        """Save a deferred notification for later delivery."""
        import uuid
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO deferred_notifications
               (defer_id, event_id, user_id, reason_code, scheduled_at,
                expires_at, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)""",
            (
                str(uuid.uuid4()), event_id, user_id, reason_code,
                scheduled_at, expires_at, time.time()
            )
        )
        conn.commit()
    
    # ========== READ OPERATIONS ==========
    
    def count_recent_notifications(self, user_id, channel, seconds_ago):
        """Count how many notifications were sent to user recently."""
        conn = self._get_connection()
        cutoff = time.time() - seconds_ago
        cursor = conn.execute(
            """SELECT COUNT(*) FROM notification_history 
               WHERE user_id = ? AND channel = ? AND sent_at > ?""",
            (user_id, channel, cutoff)
        )
        return cursor.fetchone()[0]
    
    def count_recent_by_type(self, user_id, event_type, seconds_ago):
        """Count recent notifications of a specific type."""
        conn = self._get_connection()
        cutoff = time.time() - seconds_ago
        cursor = conn.execute(
            """SELECT COUNT(*) FROM notification_history
               WHERE user_id = ? AND event_type = ? AND sent_at > ?""",
            (user_id, event_type, cutoff)
        )
        return cursor.fetchone()[0]
    
    def get_recent_messages(self, user_id, event_type, seconds_ago, limit=10):
        """Get recent notification messages (for near-duplicate checking)."""
        conn = self._get_connection()
        cutoff = time.time() - seconds_ago
        cursor = conn.execute(
            """SELECT ne.title, ne.message, ne.event_id 
               FROM notification_events ne
               JOIN notification_history nh ON ne.event_id = nh.event_id
               WHERE nh.user_id = ? AND nh.event_type = ? AND nh.sent_at > ?
               ORDER BY nh.sent_at DESC LIMIT ?""",
            (user_id, event_type, cutoff, limit)
        )
        return [dict(row) for row in cursor.fetchall()]
    
    def check_exact_duplicate(self, computed_hash, seconds_ago=3600):
        """Check if we've seen this exact notification before."""
        conn = self._get_connection()
        cutoff = time.time() - seconds_ago
        cursor = conn.execute(
            """SELECT event_id FROM notification_events
               WHERE computed_hash = ? AND received_at > ?""",
            (computed_hash, cutoff)
        )
        result = cursor.fetchone()
        return dict(result) if result else None
    
    def check_dedupe_key(self, dedupe_key, seconds_ago=3600):
        """Check if we've seen this dedupe_key before."""
        conn = self._get_connection()
        cutoff = time.time() - seconds_ago
        cursor = conn.execute(
            """SELECT event_id FROM notification_events
               WHERE dedupe_key = ? AND received_at > ?""",
            (dedupe_key, cutoff)
        )
        result = cursor.fetchone()
        return dict(result) if result else None
    
    def get_last_notification_time(self, user_id, event_type):
        """Get the timestamp of the last notification of this type."""
        conn = self._get_connection()
        cursor = conn.execute(
            """SELECT MAX(sent_at) as last_sent FROM notification_history
               WHERE user_id = ? AND event_type = ?""",
            (user_id, event_type)
        )
        result = cursor.fetchone()
        return result[0] if result and result[0] else None
    
    # ========== QUERY OPERATIONS (for API and Dashboard) ==========
    
    def get_decisions(self, user_id=None, decision_filter=None, limit=50):
        """Get decision history with optional filters."""
        conn = self._get_connection()
        query = "SELECT * FROM decision_audit_log WHERE 1=1"
        params = []
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
        if decision_filter:
            query += " AND decision = ?"
            params.append(decision_filter)
        
        query += " ORDER BY decided_at DESC LIMIT ?"
        params.append(limit)
        
        cursor = conn.execute(query, params)
        results = []
        for row in cursor.fetchall():
            row_dict = dict(row)
            if row_dict.get('pipeline_trace'):
                row_dict['pipeline_trace'] = json.loads(row_dict['pipeline_trace'])
            results.append(row_dict)
        return results
    
    def get_stats(self):
        """Get overall statistics for the dashboard."""
        conn = self._get_connection()
        
        stats = {}
        
        # Total events processed
        cursor = conn.execute("SELECT COUNT(*) FROM decision_audit_log")
        stats["total_processed"] = cursor.fetchone()[0]
        
        # Decision breakdown
        cursor = conn.execute(
            """SELECT decision, COUNT(*) as count 
               FROM decision_audit_log GROUP BY decision"""
        )
        stats["decision_breakdown"] = {row[0]: row[1] for row in cursor.fetchall()}
        
        # Top suppression reasons
        cursor = conn.execute(
            """SELECT reason_code, COUNT(*) as count 
               FROM decision_audit_log 
               WHERE decision = 'NEVER'
               GROUP BY reason_code 
               ORDER BY count DESC LIMIT 10"""
        )
        stats["top_suppression_reasons"] = {row[0]: row[1] for row in cursor.fetchall()}
        
        # Recent decisions
        cursor = conn.execute(
            """SELECT * FROM decision_audit_log 
               ORDER BY decided_at DESC LIMIT 20"""
        )
        stats["recent_decisions"] = []
        for row in cursor.fetchall():
            row_dict = dict(row)
            if row_dict.get('pipeline_trace'):
                row_dict['pipeline_trace'] = json.loads(row_dict['pipeline_trace'])
            stats["recent_decisions"].append(row_dict)
        
        # Average processing time
        cursor = conn.execute(
            "SELECT AVG(processing_time_ms) FROM decision_audit_log"
        )
        avg = cursor.fetchone()[0]
        stats["avg_processing_time_ms"] = round(avg, 2) if avg else 0
        
        return stats
    
    def get_deferred(self, status="PENDING"):
        """Get deferred notifications."""
        conn = self._get_connection()
        cursor = conn.execute(
            "SELECT * FROM deferred_notifications WHERE status = ? ORDER BY scheduled_at",
            (status,)
        )
        return [dict(row) for row in cursor.fetchall()]


# Create a single database instance (singleton pattern)
db = Database()