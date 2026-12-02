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
                user_id    INTEGER NOT NULL,
                event_time INTEGER NOT NULL,
                code       TEXT NOT NULL,
                PRIMARY KEY (user_id, event_time, code)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_notifications (
                user_id    INTEGER PRIMARY KEY,
                notify_on  TEXT,
                notify_off TEXT
            )
        """)


        version = conn.execute("PRAGMA user_version").fetchone()[0]

        if version < 1:
            columns = [
                row[1]
                for row in conn.execute(
                    "PRAGMA table_info(notifications)"
                ).fetchall()
            ]
            if "region" in columns:
                conn.execute("DROP TABLE notifications")
                conn.execute("""
                    CREATE TABLE notifications (
                        user_id    INTEGER NOT NULL,
                        event_time INTEGER NOT NULL,
                        code       TEXT NOT NULL,
                        PRIMARY KEY (user_id, event_time, code)
                    )
                """)
            conn.execute("PRAGMA user_version = 1")


def check_is_sended(user_id,event_time, code):
    with sqlite3.connect(DB_NAME) as conn:
        row = conn.execute(
            "SELECT 1 FROM notifications WHERE user_id = ? AND event_time = ?"
            " AND code = ?",
            (user_id, int(event_time), code),
        ).fetchone()
        return row is not None


def add_notification(user_id,event_time, code):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO notifications (user_id, event_time, code)"
            " VALUES (?, ?, ?)",
            (user_id, int(event_time), code),
        )

def save_user_notifications(user_id, active):
    on_mins = sorted(
        [item.split(":")[1] for item in active if item.startswith("on:")],
        key = int,
    )
    off_mins = sorted([item.split(":")[1] for item in active if item.startswith("off:")],
        key = int,)

    notify_on_str = ",".join(on_mins) if on_mins else None
    notify_off_str = ",".join(off_mins) if off_mins else None
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            """
            INSERT INTO user_notifications (user_id, notify_on, notify_off)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                notify_on = excluded.notify_on,
                notify_off = excluded.notify_off
            """,
            (user_id, notify_on_str, notify_off_str),
        )
        conn.commit()


def get_user_notifications(user_id):
    with sqlite3.connect(DB_NAME) as conn:
        c = conn.execute("SELECT notify_on,notify_off FROM user_notifications WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        if not row:
            return set()
        notify_on, notify_off = row
        active=set()
        if notify_on:
            for el in notify_on.split(","):
                active.add(f"on:{el}")
        if notify_off:
            for el in notify_off.split(","):
                active.add(f"off:{el}")

        return active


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
            "DELETE FROM notifications WHERE event_time < ?", (cutoff,)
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
