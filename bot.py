import os
import telebot
from dotenv import load_dotenv
import requests
import sqlite3
import threading
import time

load_dotenv()
bot = telebot.TeleBot(os.getenv("BOT_TOKEN"))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

answers = {}

DB_PATH = "leads.db"
FIELDS = ("name", "niche", "need", "budget_raw", "deadline")


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            name TEXT,
            niche TEXT,
            need TEXT,
            budget_raw TEXT,
            deadline TEXT,
            status TEXT NOT NULL DEFAULT 'in_progress',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT,
            reminded INTEGER NOT NULL DEFAULT 0
        )
    """)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(leads)")]
    if "updated_at" not in columns:
        conn.execute("ALTER TABLE leads ADD COLUMN updated_at TEXT")
    if "reminded" not in columns:
        conn.execute("ALTER TABLE leads ADD COLUMN reminded INTEGER NOT NULL DEFAULT 0")
    conn.commit()
    conn.close()


def save_answer(chat_id, field, value):
    if field not in FIELDS:
        raise ValueError(f"Неизвестное поле: {field}")
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT id FROM leads WHERE chat_id = ? AND status = 'in_progress'",
            (chat_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                f"INSERT INTO leads (chat_id, {field}, updated_at) VALUES (?, ?, datetime('now'))",
                (chat_id, value),
            )
        else:
            conn.execute(
                f"UPDATE leads SET {field} = ?, updated_at = datetime('now') WHERE id = ?",
                (value, row[0]),
            )
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"Ошибка базы: {e}")


def mark_sent(chat_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "UPDATE leads SET status = 'sent' "
            "WHERE chat_id = ? AND status = 'in_progress'",
            (chat_id,),
        )
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"Ошибка базы: {e}")


def reset_draft(chat_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "DELETE FROM leads WHERE chat_id = ? AND status = 'in_progress'",
            (chat_id,),
        )
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"Ошибка базы: {e}")


REMINDER_MINUTES = 60
CHECK_SECONDS = 600
NEXT_QUESTIONS = {
    "budget_raw": "4/5. Какой бюджет? Можно в сумах или долларах. Если пока не знаете, так и напишите.",
    "deadline": "5/5. Когда нужно запустить?",
}

ABANDONED_SQL = """
    SELECT id, chat_id, budget_raw
    FROM leads
    WHERE status = 'in_progress'
      AND reminded = 0
      AND need IS NOT NULL AND need != ''
      AND deadline IS NULL
      AND updated_at < datetime('now', ?)
"""


def send_reminders():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(ABANDONED_SQL, (f"-{REMINDER_MINUTES} minutes",)).fetchall()
    for lead_id, chat_id, budget_raw in rows:
        conn.execute("UPDATE leads SET reminded = 1 WHERE id = ?", (lead_id,))
        conn.commit()
        if budget_raw is None:
            question = NEXT_QUESTIONS["budget_raw"]
        else:
            question = NEXT_QUESTIONS["deadline"]
        try:
            bot.send_message(chat_id, f"Вы не закончили заявку, давайте продолжим.\n\n{question}")
        except Exception as e:
            print(f"Не удалось напомнить {chat_id}: {e}")
    conn.close()


def reminder_loop():
    while True:
        try:
            send_reminders()
        except sqlite3.Error as e:
            print(f"Ошибка базы в напоминаниях: {e}")
        time.sleep(CHECK_SECONDS)


@bot.message_handler(commands=["start"])
def start(message):
    answers[message.chat.id] = {}
    reset_draft(message.chat.id)
    bot.send_message(
        message.chat.id,
        "Здравствуйте! Задам 5 коротких вопросов, чтобы менеджер сразу понял вашу задачу.\n\n"
        "1/5. Как вас зовут?",
    )
    bot.register_next_step_handler(message, get_name)


def is_restart(message):
    if message.text == "/start":
        start(message)
        return True
    return False


def is_not_text(message, step):
    if message.text is None:
        bot.send_message(message.chat.id, "Пока я понимаю только текст. Напишите ответ, пожалуйста.")
        bot.register_next_step_handler(message, step)
        return True
    return False


def get_name(message):
    if is_restart(message):
        return
    if is_not_text(message, get_name):
        return
    answers[message.chat.id]["name"] = message.text
    save_answer(message.chat.id, "name", message.text)
    bot.send_message(message.chat.id, "2/5. Чем занимается ваш бизнес?")
    bot.register_next_step_handler(message, get_niche)


def get_niche(message):
    if is_restart(message):
        return
    if is_not_text(message, get_niche):
        return
    answers[message.chat.id]["niche"] = message.text
    save_answer(message.chat.id, "niche", message.text)
    bot.send_message(message.chat.id, "3/5. Что нужно сделать?")
    bot.register_next_step_handler(message, get_need)


def get_need(message):
    if is_restart(message):
        return
    if is_not_text(message, get_need):
        return
    answers[message.chat.id]["need"] = message.text
    save_answer(message.chat.id, "need", message.text)
    bot.send_message(
        message.chat.id,
        "4/5. Какой бюджет? Можно в сумах или долларах. Если пока не знаете, так и напишите.",
    )
    bot.register_next_step_handler(message, get_budget)


def get_budget(message):
    if is_restart(message):
        return
    if is_not_text(message, get_budget):
        return
    answers[message.chat.id]["budget"] = message.text
    save_answer(message.chat.id, "budget_raw", message.text)
    bot.send_message(message.chat.id, "5/5. Когда нужно запустить?")
    bot.register_next_step_handler(message, get_deadline)


def get_deadline(message):
    if is_restart(message):
        return
    if is_not_text(message, get_deadline):
        return
    answers[message.chat.id]["deadline"] = message.text
    save_answer(message.chat.id, "deadline", message.text)
    a = answers[message.chat.id]
    summary = (
        f"Имя: {a['name']}\n"
        f"Ниша: {a['niche']}\n"
        f"Задача: {a['need']}\n"
        f"Бюджет: {a['budget']}\n"
        f"Сроки: {a['deadline']}"
    )
    try:
        response = requests.post(WEBHOOK_URL, json={"text": summary}, timeout=10)
        response.raise_for_status()
        bot.send_message(
            message.chat.id,
            "Спасибо! Заявка передана менеджеру, он скоро свяжется с вами.\n\n" + summary,
        )
        mark_sent(message.chat.id)
    except requests.RequestException:
        bot.send_message(
            message.chat.id,
            "Не получилось отправить заявку. Попробуйте ещё раз через несколько минут: /start",
        )

init_db()
threading.Thread(target=reminder_loop, daemon=True).start()
bot.infinity_polling()