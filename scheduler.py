from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import date
import logging
import json
import os
from database import (
    get_all_users_with_notification,
    get_tasks_by_date,
    assign_daily_goals,
    get_today_goals,
    is_holiday
)

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

SCHEDULE_FILE = os.getenv("SCHEDULE_FILE", "schedule.json")

def load_schedule():
    if not os.path.exists(SCHEDULE_FILE):
        return {}
    with open(SCHEDULE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def get_schedule_for_day(day_of_week):
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    day_name = weekdays[day_of_week]
    schedule = load_schedule()
    day_data = schedule.get(day_name, [])
    return [(item["subject"], item["time"]) for item in day_data]

async def send_daily_summary_to_all(bot):
    users = get_all_users_with_notification()
    today = date.today()
    day_of_week = today.weekday()
    schedule_today = get_schedule_for_day(day_of_week)

    for user_id, notif_time in users:
        # Назначаем цели, если ещё не назначены на сегодня
        existing = get_today_goals(user_id)
        if not any(existing.values()):
            assign_daily_goals(user_id)

        tasks = get_tasks_by_date(user_id, today)
        goals = get_today_goals(user_id)
        holiday_desc = is_holiday(user_id, today)

        message = f"🌅 Доброе утро! Сегодня {today.strftime('%d.%m.%Y')}\n\n"

        if holiday_desc:
            message += f"🎉 {holiday_desc}\n\n"
        elif schedule_today:
            message += "📚 Расписание:\n"
            for subject, time_str in schedule_today:
                message += f"   {time_str} {subject}\n"
        else:
            message += "📚 Расписания на сегодня нет.\n"

        if tasks:
            message += "\n✅ Задачи на сегодня:\n"
            for task_id, text, due_time, tag in tasks:
                time_str = due_time if due_time else ""
                message += f"   {time_str} {text} [{tag}]\n"
        else:
            message += "\n✅ Задач на сегодня нет.\n"

        if any(goals.values()):
            message += "\n🎯 Цели на день:\n"
            if goals['easy']:
                message += "   Легкие:\n"
                for g in goals['easy']:
                    status = "✅" if g['completed'] else "⬜"
                    message += f"      {status} {g['text']}\n"
            if goals['medium']:
                message += "   Средние:\n"
                for g in goals['medium']:
                    status = "✅" if g['completed'] else "⬜"
                    message += f"      {status} {g['text']}\n"
            if goals['hard']:
                message += "   Объемные:\n"
                for g in goals['hard']:
                    status = "✅" if g['completed'] else "⬜"
                    message += f"      {status} {g['text']}\n"

        try:
            await bot.send_message(chat_id=user_id, text=message)
        except Exception as e:
            logger.error(f"Не удалось отправить сводку пользователю {user_id}: {e}")

def setup_scheduler(bot):
    trigger = CronTrigger(hour=7, minute=30, timezone='Europe/Moscow')
    scheduler.add_job(
        send_daily_summary_to_all,
        trigger,
        args=[bot],
        id='daily_summary'
    )
    scheduler.start()
    logger.info("Планировщик запущен")
