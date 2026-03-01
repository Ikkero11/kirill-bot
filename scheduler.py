from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import date
import logging
import json
import os
from database import get_tasks_by_date, get_all_users_with_notification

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
        tasks = get_tasks_by_date(user_id, today)
        
        message = f"🌅 Доброе утро! Сегодня {today.strftime('%d.%m.%Y')}\n\n"
        
        if schedule_today:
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
