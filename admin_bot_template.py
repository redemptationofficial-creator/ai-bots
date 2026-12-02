# -*- coding: utf-8 -*-
"""admin_bot_template.py — Telegram-бот продажник (режим Заработать).
Сценарий /start -> бизнес -> клиенты -> проблема -> тариф -> контакт.
Запись в SQLite leads.db + уведомление Капитану (ADMIN_CHAT_ID).
Секреты НЕ хардкодятся: читаются из окружения / .env (локально) или Railway/PythonAnywhere Variables.
Стек: python-telegram-bot 22.x + СВОЙ request-слой на sync-httpx (async-httpcore/anyio не
обходит блокировку api.telegram.org из РФ, sync-httpx с DNS-патчем — проходит).
"""
import asyncio
import logging
import os
import socket
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ConversationHandler, ContextTypes, filters
from telegram.request import BaseRequest, RequestData
from telegram._utils.defaultvalue import DefaultValue

# --- DNS-обход api.telegram.org (провайдер РФ режет резолв имени) ---
_TG_OVERRIDE = {"api.telegram.org": "149.154.167.220",
                "file.telegram.org": "149.154.167.99"}
_orig_getaddrinfo = socket.getaddrinfo


def _tg_resolver(host, port, family=0, type_sock=0, proto=0, flags=0):
    remap = _TG_OVERRIDE.get(host)
    if remap and family in (0, socket.AF_INET):
        return _orig_getaddrinfo(remap, port, socket.AF_INET, type_sock, proto, flags)
    return _orig_getaddrinfo(host, port, family, type_sock, proto, flags)


socket.getaddrinfo = _tg_resolver

_LOCK_SOCK = None


class SyncHTTPXRequest(BaseRequest):
    """Синхронный httpx-клиент в потоке — обходит блокировку async-anyio из РФ."""

    def __init__(self, timeout: float = 90.0) -> None:
        super().__init__()
        self._timeout = timeout

    @property
    def read_timeout(self) -> Optional[float]:
        return self._timeout

    async def initialize(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def do_request(
        self,
        url: str,
        method: str,
        request_data: Optional[RequestData] = None,
        read_timeout=BaseRequest.DEFAULT_NONE,
        write_timeout=BaseRequest.DEFAULT_NONE,
        connect_timeout=BaseRequest.DEFAULT_NONE,
        pool_timeout=BaseRequest.DEFAULT_NONE,
    ) -> tuple[int, bytes]:
        files = request_data.multipart_data if request_data else None
        data = request_data.json_parameters if request_data else None
        t = self._timeout
        if isinstance(read_timeout, DefaultValue):
            read_timeout = t
        if isinstance(connect_timeout, DefaultValue):
            connect_timeout = t

        def _run() -> tuple[int, bytes]:
            with httpx.Client(timeout=httpx.Timeout(t, connect=connect_timeout, read=read_timeout)) as c:
                r = c.request(method, url, headers={"User-Agent": self.USER_AGENT},
                              files=files, data=data)
                return r.status_code, r.content

        return await asyncio.to_thread(_run)


# --- .env ---
def _load_env() -> None:
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)

_load_env()

BOT_TOKEN = os.environ.get("BOT_TOKEN", os.environ.get("ADMIN_BOT_TOKEN", ""))
ADMIN_CHAT_ID = os.environ.get("ADMIN_CHAT_ID", "")
DB_FILE = Path(__file__).resolve().parent / "leads.db"

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан (проверь .env или Variables).")
if not ADMIN_CHAT_ID:
    raise SystemExit("ADMIN_CHAT_ID не задан.")

log = logging.getLogger("salesbot")
log.propagate = False
log.setLevel(logging.INFO)
_fh = logging.FileHandler(Path(__file__).resolve().parent / "salesbot.log", encoding="utf-8")
_fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
_fh.setFormatter(_fmt)
log.addHandler(_fh)
# дублировать в stdout (для терминального запуска)
log.addHandler(logging.StreamHandler())
# HTTP-цикл (httpx) — тоже в salesbot.log для проверки поллинга
logging.getLogger("httpx").addHandler(_fh)
logging.getLogger("httpx").setLevel(logging.INFO)

# --- FSM-состояния ---
BUSINESS, CLIENTS, PROBLEM, TARIFF, CONTACT = range(5)


def init_db() -> None:
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business TEXT,
            clients TEXT,
            problem TEXT,
            tariff TEXT,
            contact TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.commit()
    conn.close()


def _save_lead(data: dict) -> int:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.execute(
        """INSERT INTO leads (business, clients, problem, tariff, contact)
           VALUES (?, ?, ?, ?, ?)""",
        (data.get("business", ""), data.get("clients", ""), data.get("problem", ""),
         data.get("tariff", ""), data.get("contact", "")),
    )
    conn.commit()
    lead_id = cur.lastrowid
    conn.close()
    return lead_id


def _lead_text(data: dict, lead_id: int) -> str:
    return (
        "\U0001f4c8 НОВАЯ ЗАЯВКА (продажник)\n"
        f"ID: {lead_id}\n"
        f"Бизнес: {data.get('business', '—')}\n"
        f"Клиенты/поток: {data.get('clients', '—')}\n"
        f"Проблема: {data.get('problem', '—')}\n"
        f"Тариф: {data.get('tariff', '—')}\n"
        f"Контакт: {data.get('contact', '—')}"
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "Здравствуйте! \U0001f44b Я помогу подобрать решение.\n\n"
        "Расскажите, какой у вас бизнес?"
    )
    return BUSINESS


async def ask_clients(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["business"] = update.message.text.strip()
    await update.message.reply_text("Сколько клиентов у вас в месяц (примерно)?")
    return CLIENTS


async def ask_problem(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["clients"] = update.message.text.strip()
    await update.message.reply_text("Какая сейчас главная проблема или боль?")
    return PROBLEM


async def ask_tariff(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["problem"] = update.message.text.strip()
    await update.message.reply_text("Какой тариф вам интересен?")
    return TARIFF


async def ask_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["tariff"] = update.message.text.strip()
    await update.message.reply_text(
        "Отлично! Оставьте имя и контакт для связи (телефон или @username):"
    )
    return CONTACT


async def finish(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    data = context.user_data
    data["contact"] = update.message.text.strip()
    lead_id = _save_lead(data)

    await update.message.reply_text(
        f"Спасибо, {data.get('contact', '')}! Заявка принята.\n"
        "Мы свяжемся с вами в ближайшее время."
    )

    # Уведомление Капитану
    try:
        await context.bot.send_message(ADMIN_CHAT_ID, _lead_text(data, lead_id))
        log.info("lead %s sent to admin", lead_id)
    except Exception as e:  # noqa: BLE001
        log.error("admin notify failed: %s", e)
        await update.message.reply_text(f"(не смог отправить уведомление: {e})")

    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Отменено. /start — начать снова.")
    context.user_data.clear()
    return ConversationHandler.END


async def post_init(app: Application) -> None:
    me = await app.bot.get_me()
    log.info("Бот запущен: @%s (id=%s)", me.username, me.id)


def acquire_single_instance() -> None:
    """Защита от дублей: держим локальный порт. Второй инстанс выходит."""
    global _LOCK_SOCK
    import socket as _sock
    s = _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 8765))
        s.listen(1)
        _LOCK_SOCK = s
    except OSError:
        raise SystemExit("Бот уже запущен (порт 8765 занят). Дубль не поднимаю.")


def main() -> None:
    acquire_single_instance()
    init_db()
    req = SyncHTTPXRequest(timeout=90.0)
    log.info("прокси не нужен: sync-httpx + DNS-обход")
    app = Application.builder().token(BOT_TOKEN).request(req).get_updates_request(req).post_init(post_init).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", cmd_start)],
        states={
            BUSINESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_clients)],
            CLIENTS: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_problem)],
            PROBLEM: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_tariff)],
            TARIFF: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_contact)],
            CONTACT: [MessageHandler(filters.TEXT & ~filters.COMMAND, finish)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(conv)
    app.run_polling()


if __name__ == "__main__":
    main()
