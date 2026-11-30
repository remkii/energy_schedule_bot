import json
import os
import sqlite3
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


DB_NAME = os.getenv("DB_PATH", "users_data.db")


db_dir = os.path.dirname(DB_NAME)
if db_dir:
    os.makedirs(db_dir, exist_ok=True)


def create_db():
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id    INTEGER PRIMARY KEY,
                region     TEXT,
                group_name TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schedules (
                region      TEXT NOT NULL,
                group_name  TEXT NOT NULL,
                day         INTEGER NOT NULL,
                slots       TEXT NOT NULL,
                site_update TEXT,
                PRIMARY KEY (region, group_name, day)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                region      TEXT NOT NULL,
                group_name  TEXT NOT NULL,
                start_time  INTEGER NOT NULL,
                PRIMARY KEY (region, group_name, start_time)
            )
        """)


def check_is_sended(region, group_name, start_time):
    with sqlite3.connect(DB_NAME) as conn:
        row = conn.execute(
            "SELECT 1 FROM notifications WHERE region = ? AND group_name = ? AND start_time = ?",
            (region, group_name, int(start_time))
        ).fetchone()
        return row is not None


def add_notification(region, group_name, start_time):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO notifications (region, group_name, start_time) VALUES (?, ?, ?)",
            (region, group_name, int(start_time))
        )


def save_schedule(region, group_name, day, slots, site_update):
    new_slots = json.dumps(slots, sort_keys=True)
    with sqlite3.connect(DB_NAME) as conn:
        row = conn.execute(
            "SELECT slots FROM schedules WHERE region=? AND group_name=? AND day=?",
            (region, group_name, day)
        ).fetchone()
        if row is None:
            status = "new"
        elif row[0] == new_slots:
            status = "same"
        else:
            status = "changed"
        conn.execute("""
            INSERT INTO schedules (region, group_name, day, slots, site_update)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(region, group_name, day) DO UPDATE SET
                slots = excluded.slots,
                site_update = excluded.site_update
        """, (region, group_name, day, new_slots, site_update))
        return status


def get_schedule_by_group_and_region(region, group_name):
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute(
            "SELECT day, slots, site_update FROM schedules WHERE region=? AND group_name=? ORDER BY day",
            (region, group_name)
        ).fetchall()


def delete_junk_from_notifications(keep_hours=24):
    cutoff = int(time.time()) - keep_hours * 3600
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute(
            "DELETE FROM notifications WHERE start_time < ?", (cutoff,)
        )
        return cur.rowcount


def delete_junk_from_schedule(keep_days=0):
    now = datetime.now(ZoneInfo("Europe/Kyiv"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = int((midnight - timedelta(days=keep_days)).timestamp())
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute("DELETE FROM schedules WHERE day < ?", (cutoff,))
        return cur.rowcount


def get_user(user_id):
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute(
            "SELECT region, group_name FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()


def get_users_by_group_and_region(region, group_name):
    with sqlite3.connect(DB_NAME) as conn:
        rows = conn.execute(
            "SELECT user_id FROM users WHERE region = ? AND group_name = ?",
            (region, group_name)
        ).fetchall()
        return [row[0] for row in rows]


def save_user(user_id, region, group_name):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            INSERT INTO users (user_id, region, group_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                region = excluded.region,
                group_name = excluded.group_name
        """, (user_id, region, group_name))
