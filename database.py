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
        # пул ежедневных целей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_goals_pool (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                text TEXT NOT NULL,
                enabled INTEGER DEFAULT 1
            )
        ''')
        # история назначений целей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_goal_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                goal_id INTEGER NOT NULL,
                assigned_date DATE NOT NULL,
                completed INTEGER DEFAULT 0,
                FOREIGN KEY(goal_id) REFERENCES daily_goals_pool(id)
            )
        ''')
        # рецепты
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                text TEXT NOT NULL,
                UNIQUE(user_id, name)
            )
        ''')
        # каникулы
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS holidays (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                start_date DATE NOT NULL,
                end_date DATE NOT NULL,
                description TEXT
            )
        ''')
        # индивидуальное расписание пользователя
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                day_of_week INTEGER NOT NULL,  -- 0-6 (пн=0, вс=6)
                subject TEXT NOT NULL,
                start_time TEXT,                -- в формате 'HH:MM'
                week_type TEXT DEFAULT 'both'    -- 'both', 'odd', 'even'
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

# --- Работа с ежедневными целями ---
def add_goal_to_pool(user_id, goal_type, text):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO daily_goals_pool (user_id, type, text)
            VALUES (?, ?, ?)
        ''', (user_id, goal_type, text))
        conn.commit()
        return cursor.lastrowid

def get_available_goals(user_id, goal_type, exclude_days=2):
    """
    Возвращает список (id, text) целей заданного типа,
    которые не назначались последние exclude_days дней.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT goal_id FROM daily_goal_history
            WHERE user_id = ? AND assigned_date >= date('now', '-' || ? || ' days')
        ''', (user_id, exclude_days))
        recent = [row[0] for row in cursor.fetchall()]

        if recent:
            placeholders = ','.join(['?'] * len(recent))
            query = f'''
                SELECT id, text FROM daily_goals_pool
                WHERE user_id = ? AND type = ? AND enabled = 1
                AND id NOT IN ({placeholders})
            '''
            params = [user_id, goal_type] + recent
        else:
            query = '''
                SELECT id, text FROM daily_goals_pool
                WHERE user_id = ? AND type = ? AND enabled = 1
            '''
            params = [user_id, goal_type]

        cursor.execute(query, params)
        return cursor.fetchall()

def assign_daily_goals(user_id):
    """Назначает цели на сегодня (3 лёгкие, 2 средние, 1 объёмная)."""
    assigned = {'easy': [], 'medium': [], 'hard': []}
    today = date.today().isoformat()
    goals_needed = {'easy': 3, 'medium': 2, 'hard': 1}

    with get_connection() as conn:
        cursor = conn.cursor()
        for goal_type, needed in goals_needed.items():
            available = get_available_goals(user_id, goal_type)
            if len(available) < needed:
                # Если не хватает, берём любые из этого типа
                cursor.execute('''
                    SELECT id, text FROM daily_goals_pool
                    WHERE user_id = ? AND type = ? AND enabled = 1
                ''', (user_id, goal_type))
                available = cursor.fetchall()
            selected = available[:needed]
            for goal_id, text in selected:
                cursor.execute('''
                    INSERT INTO daily_goal_history (user_id, goal_id, assigned_date)
                    VALUES (?, ?, ?)
                ''', (user_id, goal_id, today))
                assigned[goal_type].append(text)
        conn.commit()
    return assigned

def get_today_goals(user_id):
    """Возвращает цели, назначенные на сегодня, с их статусом."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT g.type, g.text, h.completed
            FROM daily_goal_history h
            JOIN daily_goals_pool g ON h.goal_id = g.id
            WHERE h.user_id = ? AND h.assigned_date = date('now')
        ''', (user_id,))
        rows = cursor.fetchall()
        goals = {'easy': [], 'medium': [], 'hard': []}
        for goal_type, text, completed in rows:
            goals[goal_type].append({'text': text, 'completed': completed})
        return goals

def mark_goal_completed(user_id, goal_text):
    """Отмечает цель выполненной (по тексту, в рамках сегодняшнего дня)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE daily_goal_history
            SET completed = 1
            WHERE user_id = ? AND assigned_date = date('now')
            AND goal_id IN (SELECT id FROM daily_goals_pool WHERE text = ?)
        ''', (user_id, goal_text))
        conn.commit()
        return cursor.rowcount > 0

# --- Рецепты ---
def add_recipe(user_id, name, text):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO recipes (user_id, name, text)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, name) DO UPDATE SET text = excluded.text
        ''', (user_id, name.lower(), text))
        conn.commit()

def get_recipe(user_id, name):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT text FROM recipes
            WHERE user_id = ? AND name = ?
        ''', (user_id, name.lower()))
        row = cursor.fetchone()
        return row[0] if row else None

def get_all_recipe_names(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT name FROM recipes WHERE user_id = ? ORDER BY name', (user_id,))
        return [row[0] for row in cursor.fetchall()]

# --- Каникулы ---
def add_holiday(user_id, start_date, end_date, description=''):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO holidays (user_id, start_date, end_date, description)
            VALUES (?, ?, ?, ?)
        ''', (user_id, start_date.isoformat(), end_date.isoformat(), description))
        conn.commit()

def is_holiday(user_id, check_date):
    """Возвращает описание каникул, если дата попадает в период, иначе None."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT description FROM holidays
            WHERE user_id = ? AND start_date <= ? AND end_date >= ?
        ''', (user_id, check_date.isoformat(), check_date.isoformat()))
        row = cursor.fetchone()
        return row[0] if row else None

# --- Индивидуальное расписание пользователя ---
def add_schedule_item(user_id, day_of_week, subject, start_time=None, week_type='both'):
    """Добавляет один урок в расписание пользователя."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO user_schedule (user_id, day_of_week, subject, start_time, week_type)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, day_of_week, subject, start_time, week_type))
        conn.commit()
        return cursor.lastrowid

def get_user_schedule(user_id, day_of_week, week_parity=None):
    """
    Возвращает список уроков пользователя на конкретный день.
    Если week_parity задан ('odd'/'even'), возвращаются только уроки с соответствующим week_type или 'both'.
    Результат: список кортежей (subject, start_time)
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        if week_parity:
            cursor.execute('''
                SELECT subject, start_time FROM user_schedule
                WHERE user_id = ? AND day_of_week = ? AND (week_type = ? OR week_type = 'both')
                ORDER BY start_time
            ''', (user_id, day_of_week, week_parity))
        else:
            cursor.execute('''
                SELECT subject, start_time FROM user_schedule
                WHERE user_id = ? AND day_of_week = ?
                ORDER BY start_time
            ''', (user_id, day_of_week))
        return cursor.fetchall()

def delete_user_schedule_item(user_id, item_id):
    """Удаляет конкретный урок по его ID."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM user_schedule WHERE user_id = ? AND id = ?', (user_id, item_id))
        conn.commit()
        return cursor.rowcount > 0

def clear_user_schedule(user_id):
    """Удаляет всё расписание пользователя."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM user_schedule WHERE user_id = ?', (user_id,))
        conn.commit()
        return cursor.rowcount

def get_all_user_schedule(user_id):
    """Возвращает всё расписание пользователя (для просмотра)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, day_of_week, subject, start_time, week_type
            FROM user_schedule
            WHERE user_id = ?
            ORDER BY day_of_week, start_time
        ''', (user_id,))
        return cursor.fetchall()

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
