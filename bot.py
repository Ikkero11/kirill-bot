import logging
import os
from datetime import datetime, date, timedelta

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

import database
from scheduler import setup_scheduler, get_schedule_for_day

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Токен берётся из переменной окружения (на Bothost задаётся в панели)
BOT_TOKEN = "7369531622:AAFeugeIfJCslqxBtP_vaZ1H1kHlEbAEAXA"

# Инициализация базы данных
database.init_db()

# --- Обработчики команд ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Приветствие и запрос времени уведомлений."""
    await update.message.reply_text(
        "👋 Привет! Я Кирилл – твой личный помощник.\n"
        "Я помогу тебе не забывать о делах, следить за расписанием и прогрессом.\n"
        "В какое время ты хочешь получать утреннюю сводку? (например, 07:30)"
    )
    context.user_data['awaiting_time'] = True

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает текстовые сообщения (не команды)."""
    user_id = update.effective_user.id
    text = update.message.text.strip()

    # Ожидание ввода времени после /start
    if context.user_data.get('awaiting_time'):
        try:
            # Проверяем формат времени
            datetime.strptime(text, '%H:%M')
            database.set_user_notification_time(user_id, text)
            await update.message.reply_text(
                f"✅ Отлично! Буду присылать сводку в {text}.\n"
                "Теперь ты можешь добавлять дела и расписание."
            )
        except ValueError:
            await update.message.reply_text("❌ Неверный формат. Введи время в формате ЧЧ:ММ (например, 07:30).")
        context.user_data['awaiting_time'] = False
        return

    # Обработка +выполнено ...
    if text.startswith('+выполнено'):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await update.message.reply_text("Укажи тег или ID дела после +выполнено.")
            return
        arg = parts[1].strip()
        
        if arg.isdigit():
            # Отметка по ID
            task_id = int(arg)
            if database.mark_task_completed(user_id, task_id):
                await update.message.reply_text(f"✅ Дело {task_id} отмечено выполненным.")
            else:
                await update.message.reply_text(f"❌ Дело с ID {task_id} не найдено или уже выполнено.")
        else:
            # Отметка по тегу
            count = database.mark_tasks_completed_by_tag(user_id, arg)
            if count:
                await update.message.reply_text(f"✅ Отмечено выполненных дел с тегом «{arg}»: {count}.")
            else:
                await update.message.reply_text(f"❌ Нет незавершённых дел с тегом «{arg}».")
        return

    # Если ничего не подошло
    await update.message.reply_text(
        "Я не понял команду. Вот что я умею:\n"
        "/start – настройка\n"
        "/today – задачи на сегодня\n"
        "/tomorrow – расписание на завтра\n"
        "/week – задачи на неделю\n"
        "/add – добавить задачу\n"
        "+выполнено тег или id – отметить выполненное"
    )

async def today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает задачи и расписание на сегодня."""
    user_id = update.effective_user.id
    today_date = date.today()
    tasks = database.get_tasks_by_date(user_id, today_date)
    schedule = get_schedule_for_day(today_date.weekday())

    msg = f"📅 Сегодня {today_date.strftime('%d.%m.%Y')}\n\n"
    
    if schedule:
        msg += "📚 Расписание:\n"
        for subject, time_str in schedule:
            msg += f"   {time_str} {subject}\n"
    else:
        msg += "📚 Расписания на сегодня нет.\n"
    
    if tasks:
        msg += "\n✅ Задачи:\n"
        for task_id, text, due_time, tag in tasks:
            time_str = due_time if due_time else ""
            msg += f"   {time_str} {text} [{tag}] (id {task_id})\n"
    else:
        msg += "\n✅ Задач на сегодня нет.\n"
    
    await update.message.reply_text(msg)

async def tomorrow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает расписание на завтра."""
    user_id = update.effective_user.id
    tomorrow_date = date.today() + timedelta(days=1)
    schedule = get_schedule_for_day(tomorrow_date.weekday())
    
    msg = f"📅 Завтра {tomorrow_date.strftime('%d.%m.%Y')}\n\n"
    if schedule:
        msg += "📚 Расписание:\n"
        for subject, time_str in schedule:
            msg += f"   {time_str} {subject}\n"
    else:
        msg += "📚 Расписания на завтра нет.\n"
    
    await update.message.reply_text(msg)

async def week(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает задачи на ближайшие 7 дней."""
    user_id = update.effective_user.id
    today_date = date.today()
    msg = "🗓 Задачи на неделю:\n"
    found = False
    for i in range(7):
        day = today_date + timedelta(days=i)
        tasks = database.get_tasks_by_date(user_id, day)
        if tasks:
            found = True
            msg += f"\n{day.strftime('%d.%m')}:\n"
            for task_id, text, due_time, tag in tasks:
                time_str = due_time if due_time else ""
                msg += f"   {time_str} {text} [{tag}]\n"
    if not found:
        msg += "\nНет задач на ближайшую неделю."
    await update.message.reply_text(msg)

async def add_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Добавляет задачу через аргументы команды."""
    args = context.args
    if len(args) < 4:
        await update.message.reply_text(
            "Использование: /add ГГГГ-ММ-ДД ЧЧ:ММ \"текст дела\" тег\n"
            "Пример: /add 2025-03-02 09:00 \"Сдать проект\" проект"
        )
        return
    
    date_str = args[0]
    time_str = args[1]
    text = args[2]
    tag = args[3]
    
    try:
        due_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        due_time = datetime.strptime(time_str, '%H:%M').time()
    except ValueError:
        await update.message.reply_text("❌ Неверный формат даты или времени. Используй ГГГГ-ММ-ДД и ЧЧ:ММ.")
        return
    
    task_id = database.add_task(update.effective_user.id, text, due_date, due_time, tag)
    await update.message.reply_text(f"✅ Задача добавлена с ID {task_id}.")

def main():
    """Запуск бота."""
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Регистрируем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("today", today))
    application.add_handler(CommandHandler("tomorrow", tomorrow))
    application.add_handler(CommandHandler("week", week))
    application.add_handler(CommandHandler("add", add_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # Настраиваем и запускаем планировщик
    setup_scheduler(application.bot)
    
    # Запускаем polling
    logger.info("Бот Кирилл запущен и готов к работе")
    application.run_polling()

if __name__ == "__main__":
    main()
