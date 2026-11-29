# -*- coding: utf-8 -*-
"""admin_bot_template.py — aiogram-бот «администратор» (приказ Беймакса, режим Заработать).
Сценарий: /start -> услуга -> имя -> телефон -> запись в SQLite (leads.db).
Токен: поставь в BOT_TOKEN или переменную окружения ADMIN_BOT_TOKEN.
"""
import asyncio
import os
import sqlite3

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = os.environ.get("ADMIN_BOT_TOKEN", "ВСТАВЬ_СЮДА_ТОКЕН_БОТА")
DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.db")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class AdminState(StatesGroup):
    name = State()
    phone = State()
    service = State()


# База данных
def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY,
            name TEXT,
            phone TEXT,
            service TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.commit()
    conn.close()


@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await message.answer("Здравствуйте! Я администратор. Какая услуга вас интересует?")
    await state.set_state(AdminState.service)


@dp.message(StateFilter(AdminState.service))
async def process_service(message: types.Message, state: FSMContext):
    await state.update_data(service=message.text)
    await message.answer("Как к вам обращаться?")
    await state.set_state(AdminState.name)


@dp.message(StateFilter(AdminState.name))
async def process_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text)
    await message.answer("Ваш телефон для связи?")
    await state.set_state(AdminState.phone)


@dp.message(StateFilter(AdminState.phone))
async def process_phone(message: types.Message, state: FSMContext):
    data = await state.get_data()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO leads (name, phone, service) VALUES (?, ?, ?)",
        (data["name"], message.text, data["service"]),
    )
    conn.commit()
    conn.close()
    await message.answer(
        f"Спасибо, {data['name']}! Мы перезвоним вам по номеру {message.text}."
    )
    await state.clear()


async def main():
    init_db()
    if BOT_TOKEN == "ВСТАВЬ_СЮДА_ТОКЕН_БОТА":
        raise SystemExit("Задай ADMIN_BOT_TOKEN (или поставь токен в BOT_TOKEN) и запусти снова.")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
