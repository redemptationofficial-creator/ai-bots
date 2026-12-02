# -*- coding: utf-8 -*-
"""admin_bot_template.py — Telegram-бот продажник (режим Заработать, деплой Railway).
Сценарий /start -> бизнес -> клиенты -> проблема -> тариф -> контакт.
Запись в SQLite leads.db + уведомление Капитану (ADMIN_CHAT_ID).
Секреты НЕ хардкодятся: читаются из окружения / .env (Railway Variables).
"""
import asyncio
import os
import sqlite3
from pathlib import Path

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# --- .env (локально; на Railway токены приходят из Variables) ---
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
    raise SystemExit("BOT_TOKEN не задан (проверь .env или Railway Variables).")
if not ADMIN_CHAT_ID:
    raise SystemExit("ADMIN_CHAT_ID не задан.")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class LeadState(StatesGroup):
    business = State()   # какой у вас бизнес
    clients = State()    # сколько клиентов в месяц / поток
    problem = State()    # какая проблема / боль
    tariff = State()     # какой тариф интересует
    contact = State()    # имя + контакт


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


@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await message.answer(
        "Здравствуйте! \U0001f44b Я помогу подобрать решение.\n\n"
        "Расскажите, какой у вас бизнес?"
    )
    await state.set_state(LeadState.business)


@dp.message(StateFilter(LeadState.business))
async def process_business(message: types.Message, state: FSMContext):
    await state.update_data(business=message.text.strip())
    await message.answer("Сколько клиентов у вас в месяц (примерно)?")
    await state.set_state(LeadState.clients)


@dp.message(StateFilter(LeadState.clients))
async def process_clients(message: types.Message, state: FSMContext):
    await state.update_data(clients=message.text.strip())
    await message.answer("Какая сейчас главная проблема или боль?")
    await state.set_state(LeadState.problem)


@dp.message(StateFilter(LeadState.problem))
async def process_problem(message: types.Message, state: FSMContext):
    await state.update_data(problem=message.text.strip())
    await message.answer("Какой тариф вам интересен?")
    await state.set_state(LeadState.tariff)


@dp.message(StateFilter(LeadState.tariff))
async def process_tariff(message: types.Message, state: FSMContext):
    await state.update_data(tariff=message.text.strip())
    await message.answer("Отлично! Оставьте имя и контакт для связи (телефон или @username):")
    await state.set_state(LeadState.contact)


@dp.message(StateFilter(LeadState.contact))
async def process_contact(message: types.Message, state: FSMContext):
    data = await state.get_data()
    data["contact"] = message.text.strip()
    lead_id = _save_lead(data)

    await message.answer(
        f"Спасибо, {data.get('contact', '')}! Заявка принята.\n"
        "Мы свяжемся с вами в ближайшее время."
    )

    # Уведомление Капитану
    try:
        await bot.send_message(ADMIN_CHAT_ID, _lead_text(data, lead_id))
    except Exception as e:  # noqa: BLE001 — нотификация не должна ронять бота
        await message.answer(f"(не смог отправить уведомление: {e})")

    await state.clear()


async def main():
    init_db()
    me = await bot.get_me()
    print(f"Бот запущен: @{me.username} (id={me.id})")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
