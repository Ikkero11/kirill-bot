import logging
import os
import dateparser
from datetime import datetime, date, timedelta

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

import database
from scheduler import setup_scheduler, get_schedule_for_day
from database import (
    add_goal_to_pool,
    get_today_goals,
    mark_goal_completed,
    add_recipe,
    get_recipe,
    get_all_recipe_names,
    add_holiday,
    is_holiday,
    get_progress,
    set_progress_target,
    update_progress
)

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Токен берётся из переменной окружения (на Bothost задаётся в панели)
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не установлен")

# Инициализация базы данных
database.init_db()

# --- Обработчики команд со слешем ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет! Я Кирилл – твой личный помощник.\n"
        "Я помогу тебе не забывать о делах, следить за расписанием и прогрессом.\n"
        "В какое время ты хочешь получать утреннюю сводку? (например, 07:30)"
    )
    context.user_data['awaiting_time'] = True

async def set_norm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Устанавливает норму на день: /setnorm предмет цель"""
    try:
        subject = context.args[0]
        target = int(context.args[1])
        database.set_progress_target(update.effective_user.id, subject, target)
        await update.message.reply_text(f"✅ Норма по {subject}: {target} в день.")
    except (IndexError, ValueError):
        await update.message.reply_text("Использование: /setnorm предмет число")

async def progress(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает прогресс по норме."""
    if not context.args:
        await update.message.reply_text("Укажи предмет: /progress математика")
        return
    subject = context.args[0]
    prog = database.get_progress(update.effective_user.id, subject)
    if prog:
        await update.message.reply_text(f"📊 {subject}: выполнено {prog['current']} из {prog['target']}")
    else:
        await update.message.reply_text(f"Норма по {subject} не установлена.")

async def add_progress(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Увеличивает прогресс: /addprogress предмет число"""
    try:
        subject = context.args[0]
        inc = int(context.args[1])
        database.update_progress(update.effective_user.id, subject, inc)
        await update.message.reply_text(f"✅ Прогресс по {subject} увеличен на {inc}.")
    except (IndexError, ValueError):
        await update.message.reply_text("Использование: /addprogress предмет число")

async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает расписание на указанный день или всю неделю."""
    user_id = update.effective_user.id
    weekdays = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']
    
    if context.args:
        day_input = context.args[0].lower()
        if day_input in weekdays:
            day_index = weekdays.index(day_input)
            # Для простоты не учитываем каникулы в этой команде, только расписание
            schedule = get_schedule_for_day(day_index)
            msg = f"📅 Расписание на {day_input}:\n"
            if schedule:
                for subject, time_str in schedule:
                    msg += f"   {time_str} {subject}\n"
            else:
                msg += "   Нет уроков.\n"
            await update.message.reply_text(msg)
            return
    # Без аргументов — вся неделя
    msg = "🗓 Расписание на неделю:\n"
    for i, day in enumerate(weekdays):
        schedule = get_schedule_for_day(i)
        msg += f"\n{day.capitalize()}:\n"
        if schedule:
            for subject, time_str in schedule:
                msg += f"   {time_str} {subject}\n"
        else:
            msg += "   Нет уроков.\n"
    await update.message.reply_text(msg)

async def add_goal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Добавляет цель в пул: /addgoal тип текст (тип: easy/medium/hard)"""
    try:
        goal_type = context.args[0].lower()
        if goal_type not in ('easy', 'medium', 'hard'):
            await update.message.reply_text("Тип должен быть easy, medium или hard")
            return
        text = ' '.join(context.args[1:])
        if not text:
            await update.message.reply_text("Укажи текст цели.")
            return
        add_goal_to_pool(update.effective_user.id, goal_type, text)
        await update.message.reply_text(f"✅ Цель типа {goal_type} добавлена в пул.")
    except IndexError:
        await update.message.reply_text("Использование: /addgoal тип текст (тип: easy/medium/hard)")

async def my_goals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает сегодняшние цели."""
    goals = get_today_goals(update.effective_user.id)
    if not goals['easy'] and not goals['medium'] and not goals['hard']:
        await update.message.reply_text("На сегодня цели ещё не назначены. Они появятся в утренней сводке.")
        return
    msg = "🎯 Твои цели на сегодня:\n"
    if goals['easy']:
        msg += "\nЛегкие:\n"
        for g in goals['easy']:
            status = "✅" if g['completed'] else "⬜"
            msg += f"   {status} {g['text']}\n"
    if goals['medium']:
        msg += "\nСредние:\n"
        for g in goals['medium']:
            status = "✅" if g['completed'] else "⬜"
            msg += f"   {status} {g['text']}\n"
    if goals['hard']:
        msg += "\nОбъемные:\n"
        for g in goals['hard']:
            status = "✅" if g['completed'] else "⬜"
            msg += f"   {status} {g['text']}\n"
    await update.message.reply_text(msg)

async def done_goal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмечает цель выполненной: /donegoal текст_цели"""
    if not context.args:
        await update.message.reply_text("Укажи текст цели, которую выполнил.")
        return
    text = ' '.join(context.args)
    if mark_goal_completed(update.effective_user.id, text):
        await update.message.reply_text(f"✅ Цель «{text}» отмечена выполненной!")
    else:
        await update.message.reply_text(f"❌ Не найдена сегодняшняя цель с таким текстом.")

async def set_holiday(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Устанавливает каникулы: /holiday ГГГГ-ММ-ДД ГГГГ-ММ-ДД описание"""
    try:
        start = datetime.strptime(context.args[0], '%Y-%m-%d').date()
        end = datetime.strptime(context.args[1], '%Y-%m-%d').date()
        desc = ' '.join(context.args[2:]) if len(context.args) > 2 else 'Каникулы'
        add_holiday(update.effective_user.id, start, end, desc)
        await update.message.reply_text(f"✅ Каникулы сохранены: {desc} с {start} по {end}")
    except (IndexError, ValueError):
        await update.message.reply_text("Использование: /holiday ГГГГ-ММ-ДД ГГГГ-ММ-ДД [описание]")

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

# --- Функции для отображения (вызываются из быстрых команд) ---
async def today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает задачи и расписание на сегодня."""
    user_id = update.effective_user.id
    today_date = date.today()
    tasks = database.get_tasks_by_date(user_id, today_date)
    goals = get_today_goals(user_id)
    holiday_desc = is_holiday(user_id, today_date)

    msg = f"📅 Сегодня {today_date.strftime('%d.%m.%Y')}\n\n"

    if holiday_desc:
        msg += f"🎉 {holiday_desc}\n\n"
    else:
        schedule = get_schedule_for_day(today_date.weekday())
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

    if any(goals.values()):
        msg += "\n🎯 Цели на день:\n"
        if goals['easy']:
            msg += "   Легкие:\n"
            for g in goals['easy']:
                status = "✅" if g['completed'] else "⬜"
                msg += f"      {status} {g['text']}\n"
        if goals['medium']:
            msg += "   Средние:\n"
            for g in goals['medium']:
                status = "✅" if g['completed'] else "⬜"
                msg += f"      {status} {g['text']}\n"
        if goals['hard']:
            msg += "   Объемные:\n"
            for g in goals['hard']:
                status = "✅" if g['completed'] else "⬜"
                msg += f"      {status} {g['text']}\n"

    await update.message.reply_text(msg)

async def tomorrow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает расписание на завтра."""
    user_id = update.effective_user.id
    tomorrow_date = date.today() + timedelta(days=1)
    holiday_desc = is_holiday(user_id, tomorrow_date)

    msg = f"📅 Завтра {tomorrow_date.strftime('%d.%m.%Y')}\n\n"
    if holiday_desc:
        msg += f"🎉 {holiday_desc}\n\n"
    else:
        schedule = get_schedule_for_day(tomorrow_date.weekday())
        if schedule:
            msg += "📚 Расписание:\n"
            for subject, time_str in schedule:
                msg += f"   {time_str} {subject}\n"
        else:
            msg += "📚 Расписания на завтра нет.\n"
    await update.message.reply_text(msg)

# --- Основной обработчик текстовых сообщений (быстрые команды) ---
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text.strip()

    # Ожидание ввода времени после /start
    if context.user_data.get('awaiting_time'):
        try:
            datetime.strptime(text, '%H:%M')
            database.set_user_notification_time(user_id, text)
            await update.message.reply_text(
                f"✅ Отлично! Буду присылать сводку в {text}.\n"
                "Теперь ты можешь просто писать:\n"
                "• «сегодня» – что сегодня\n"
                "• «завтра» – расписание на завтра\n"
                "• «+дело 2 марта 9.00 \"текст\" тег» – добавить дело\n"
                "• «+выполнено тег/id/текст цели» – отметить выполненное\n"
                "• «цели» – цели на сегодня\n"
                "• «прогресс предмет» – прогресс по норме\n"
                "• «+рецепт название» – начать сохранение рецепта\n"
                "• «рецепт название» – получить рецепт"
            )
        except ValueError:
            await update.message.reply_text("❌ Неверный формат. Введи время в формате ЧЧ:ММ (например, 07:30).")
        context.user_data['awaiting_time'] = False
        return

    # Ожидание текста рецепта (после +рецепт)
    if context.user_data.get('awaiting_recipe_name'):
        recipe_name = context.user_data['awaiting_recipe_name']
        recipe_text = update.message.text
        add_recipe(user_id, recipe_name, recipe_text)
        await update.message.reply_text(f"✅ Рецепт «{recipe_name}» сохранён!")
        del context.user_data['awaiting_recipe_name']
        return

    # --- Быстрые команды ---
    lower_text = text.lower()

    # 1. Добавление дела
    if text.startswith('+дело'):
        parts = text[5:].strip().split('"')
        if len(parts) < 3:
            await update.message.reply_text("❌ Неправильный формат. Используй: +дело дата время \"текст\" тег")
            return

        date_time_part = parts[0].strip()
        task_text = parts[1].strip()
        tag_part = parts[2].strip()
        tag_words = tag_part.split()
        if not tag_words:
            await update.message.reply_text("❌ Укажи тег после текста.")
            return
        tag = tag_words[-1]

        parsed = dateparser.parse(date_time_part, languages=['ru'])
        if not parsed:
            await update.message.reply_text("❌ Не удалось распознать дату и время. Пример: 2 марта 9.00")
            return

        due_date = parsed.date()
        due_time = parsed.time()
        task_id = database.add_task(user_id, task_text, due_date, due_time, tag)
        await update.message.reply_text(f"✅ Задача «{task_text}» на {due_date} {due_time.strftime('%H:%M')} с тегом «{tag}» добавлена (ID {task_id}).")
        return

    # 2. Отметка выполненного
    if text.startswith('+выполнено'):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await update.message.reply_text("Укажи тег, ID дела или текст цели после +выполнено.")
            return
        arg = parts[1].strip()

        if arg.isdigit():
            task_id = int(arg)
            if database.mark_task_completed(user_id, task_id):
                await update.message.reply_text(f"✅ Дело {task_id} отмечено выполненным.")
            else:
                await update.message.reply_text(f"❌ Дело с ID {task_id} не найдено или уже выполнено.")
            return

        if mark_goal_completed(user_id, arg):
            await update.message.reply_text(f"✅ Цель «{arg}» отмечена выполненной!")
            return

        count = database.mark_tasks_completed_by_tag(user_id, arg)
        if count:
            await update.message.reply_text(f"✅ Отмечено выполненных дел с тегом «{arg}»: {count}.")
        else:
            await update.message.reply_text(f"❌ Нет незавершённых дел с тегом «{arg}» и нет цели с таким текстом.")
        return

    # 3. Сегодня
    if lower_text in ['сегодня', 'что сегодня', 'мои дела']:
        await today(update, context)
        return

    # 4. Завтра
    if lower_text in ['завтра', 'что завтра']:
        await tomorrow(update, context)
        return

    # 5. Цели
    if lower_text in ['цели', 'мои цели', 'какие цели']:
        await my_goals(update, context)
        return

    # 6. Прогресс
    if lower_text.startswith('прогресс'):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await update.message.reply_text("Укажи предмет: прогресс английский")
            return
        subject = parts[1].strip()
        prog = get_progress(user_id, subject)
        if prog:
            await update.message.reply_text(f"📊 {subject}: выполнено {prog['current']} из {prog['target']}")
        else:
            await update.message.reply_text(f"Норма по {subject} не установлена.")
        return

    # 7. Сохранение рецепта (+рецепт)
    if text.startswith('+рецепт'):
        recipe_name = text[7:].strip()
        if not recipe_name:
            await update.message.reply_text("Укажи название рецепта после +рецепт")
            return
        context.user_data['awaiting_recipe_name'] = recipe_name
        await update.message.reply_text(f"Теперь отправь текст рецепта для «{recipe_name}» (можно несколько строк).")
        return

    # 8. Получение рецепта (рецепт)
    if lower_text.startswith('рецепт'):
        query = text[6:].strip()
        if not query:
            names = get_all_recipe_names(user_id)
            if names:
                await update.message.reply_text("📖 Твои рецепты:\n" + "\n".join(names))
            else:
                await update.message.reply_text("У тебя пока нет рецептов. Напиши: +рецепт название")
            return
        recipe_text = get_recipe(user_id, query.lower())
        if recipe_text:
            await update.message.reply_text(f"📖 {query}:\n\n{recipe_text}")
        else:
            await update.message.reply_text(f"Рецепт «{query}» не найден.")
        return

    # Если ничего не подошло
    await update.message.reply_text(
        "Я не понял. Доступные быстрые команды:\n"
        "• «сегодня» – задачи и расписание\n"
        "• «завтра» – расписание на завтра\n"
        "• «+дело 2 марта 9.00 \"текст\" тег» – добавить дело\n"
        "• «+выполнено тег/id/текст цели» – отметить выполненное\n"
        "• «цели» – цели на сегодня\n"
        "• «прогресс предмет» – прогресс\n"
        "• «+рецепт название» – начать сохранение рецепта\n"
        "• «рецепт название» – получить рецепт\n\n"
        "Для настроек используй команды с /: /start, /setnorm, /addgoal, /holiday, /week, /schedule"
    )

def main():
    application = Application.builder().token(BOT_TOKEN).build()

    # Команды со слешем
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("setnorm", set_norm))
    application.add_handler(CommandHandler("progress", progress))
    application.add_handler(CommandHandler("addprogress", add_progress))
    application.add_handler(CommandHandler("schedule", schedule_command))
    application.add_handler(CommandHandler("addgoal", add_goal))
    application.add_handler(CommandHandler("mygoals", my_goals))
    application.add_handler(CommandHandler("donegoal", done_goal))
    application.add_handler(CommandHandler("holiday", set_holiday))
    application.add_handler(CommandHandler("week", week))

    # Обработчик всех текстовых сообщений (в т.ч. быстрых команд)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Планировщик
    setup_scheduler(application.bot)

    logger.info("Бот Кирилл запущен и готов к работе")
    application.run_polling()

if __name__ == "__main__":
    main()
