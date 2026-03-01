import sqlite3
import os
from datetime import datetime, date

DB_PATH = os.getenv("DB_PATH", "kirill.db")

def get_connection():
    return sqlite3.connect(DB_PATH)

def init_db():
    with get_connection() as conn:
        cursor = conn.cursor()
        # пользователи
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                notification_time TEXT
            )
        ''')
        # задачи
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                due_date DATE NOT NULL,
                due_time TEXT,
                tag TEXT,
                completed INTEGER DEFAULT 0
            )
        ''')
        # прогресс норм
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                target INTEGER NOT NULL,
                current INTEGER DEFAULT 0,
                last_reset TEXT,
                UNIQUE(user_id, subject)
            )
        ''')
        conn.commit()

# --- Работа с задачами ---
def add_task(user_id, text, due_date, due_time=None, tag=None):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO tasks (user_id, text, due_date, due_time, tag, completed)
            VALUES (?, ?, ?, ?, ?, 0)
        ''', (user_id, text, due_date.isoformat(), due_time.isoformat() if due_time else None, tag))
        conn.commit()
        return cursor.lastrowid

def get_tasks_by_date(user_id, target_date, include_completed=False):
    with get_connection() as conn:
        cursor = conn.cursor()
        if include_completed:
            cursor.execute('''
                SELECT id, text, due_time, tag, completed FROM tasks
                WHERE user_id = ? AND due_date = ?
                ORDER BY due_time
            ''', (user_id, target_date.isoformat()))
        else:
            cursor.execute('''
                SELECT id, text, due_time, tag FROM tasks
                WHERE user_id = ? AND due_date = ? AND completed = 0
                ORDER BY due_time
            ''', (user_id, target_date.isoformat()))
        return cursor.fetchall()

def get_tasks_by_tag(user_id, tag, include_completed=False):
    with get_connection() as conn:
        cursor = conn.cursor()
        if include_completed:
            cursor.execute('''
                SELECT id, text, due_date, due_time, completed FROM tasks
                WHERE user_id = ? AND tag = ?
                ORDER BY due_date, due_time
            ''', (user_id, tag))
        else:
            cursor.execute('''
                SELECT id, text, due_date, due_time FROM tasks
                WHERE user_id = ? AND tag = ? AND completed = 0
                ORDER BY due_date, due_time
            ''', (user_id, tag))
        return cursor.fetchall()

def mark_task_completed(user_id, task_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE tasks SET completed = 1
            WHERE user_id = ? AND id = ?
        ''', (user_id, task_id))
        conn.commit()
        return cursor.rowcount > 0

def mark_tasks_completed_by_tag(user_id, tag):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE tasks SET completed = 1
            WHERE user_id = ? AND tag = ? AND completed = 0
        ''', (user_id, tag))
        conn.commit()
        return cursor.rowcount

def delete_task(user_id, task_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM tasks WHERE user_id = ? AND id = ?', (user_id, task_id))
        conn.commit()
        return cursor.rowcount > 0

# --- Работа с прогрессом ---
def set_progress_target(user_id, subject, target):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO progress (user_id, subject, target, current, last_reset)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(user_id, subject) DO UPDATE SET target = excluded.target
        ''', (user_id, subject, target, date.today().isoformat()))
        conn.commit()

def update_progress(user_id, subject, increment):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE progress SET current = current + ?
            WHERE user_id = ? AND subject = ?
        ''', (increment, user_id, subject))
        conn.commit()
        return cursor.rowcount > 0

def get_progress(user_id, subject):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT target, current FROM progress
            WHERE user_id = ? AND subject = ?
        ''', (user_id, subject))
        row = cursor.fetchone()
        if row:
            return {'target': row[0], 'current': row[1]}
        return None

# --- Настройки пользователя ---
def set_user_notification_time(user_id, time_str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO users (user_id, notification_time)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET notification_time = excluded.notification_time
        ''', (user_id, time_str))
        conn.commit()

def get_user_notification_time(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT notification_time FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        return row[0] if row else None

def get_all_users_with_notification():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT user_id, notification_time FROM users WHERE notification_time IS NOT NULL')
        return cursor.fetchall()
