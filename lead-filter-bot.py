# -*- coding: utf-8 -*-
"""LeadFilterBot (приказ 065): заявки с сайта ai-bots, 3 вопроса,
ответ «да» -> лид капитану (Michail7874), иначе -> бесплатный тариф."""
import logging
import os
from datetime import datetime

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ConversationHandler

BUSINESS, CLIENTS, READY = range(3)

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
LEAD_CHAT_ID = int(os.environ.get("LEAD_CHAT_ID", "2009220714"))  # Michail7874
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.log")

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)


def log_lead(kind: str, data: dict):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now():%Y-%m-%d %H:%M}] [{kind}] " + " | ".join(f"{k}={v}" for k, v in data.items()) + "\n")


async def start(update: Update, context) -> int:
    await update.message.reply_text("Здравствуйте! Какой у вас бизнес?")
    return BUSINESS


async def business(update: Update, context) -> int:
    context.user_data["business"] = update.message.text.strip()
    await update.message.reply_text("Сколько клиентов в день?")
    return CLIENTS


async def clients(update: Update, context) -> int:
    context.user_data["clients"] = update.message.text.strip()
    await update.message.reply_text("Готовы платить за автоматизацию? (да/нет)")
    return READY


async def ready(update: Update, context) -> int:
    context.user_data["ready"] = update.message.text.strip()
    answer = update.message.text.strip().lower()
    data = {
        "uid": update.effective_user.id,
        "business": context.user_data.get("business", "?"),
        "clients": context.user_data.get("clients", "?"),
    }
    if answer == "да":
        await context.bot.send_message(
            chat_id=LEAD_CHAT_ID,
            text=(f"Новый лид!\n"
                  f"Бизнес: {data['business']}\n"
                  f"Клиентов: {data['clients']}\n"
                  f"Готов платить: да\n"
                  f"uid: {data['uid']}"),
        )
        log_lead("ЛИД", {**data, "ready": "да"})
        await update.message.reply_text("Отлично! Мы свяжемся с вами в течение часа.")
    else:
        log_lead("НЕ_ЛИД", {**data, "ready": answer})
        await update.message.reply_text("Попробуйте бесплатный тариф: https://t.me/SoulCodeAssistant_bot")
    return ConversationHandler.END


async def cancel(update: Update, context) -> int:
    await update.message.reply_text("Отменено. Если передумаете — нажмите /start.")
    return ConversationHandler.END


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN не задан: создайте .env рядом с ботом или экспортируйте переменную.")
    app = Application.builder().token(TOKEN).build()
    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            BUSINESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, business)],
            CLIENTS: [MessageHandler(filters.TEXT & ~filters.COMMAND, clients)],
            READY: [MessageHandler(filters.TEXT & ~filters.COMMAND, ready)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(conv)
    logging.info("LeadFilterBot запущен")
    app.run_polling()


if __name__ == "__main__":
    main()
