
import os
import sqlite3
import random
import asyncio
from datetime import date

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL = os.getenv("CHANNEL", "")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

bot = Bot(TOKEN)
dp = Dispatcher()

db = sqlite3.connect("starfarm.db")
db.execute("""
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY,
 coins INTEGER DEFAULT 0,
 daily TEXT DEFAULT ''
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS referrals(
 invited INTEGER PRIMARY KEY,
 inviter INTEGER
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS claims(
 uid INTEGER,
 task TEXT,
 PRIMARY KEY(uid, task)
)
""")
db.commit()

games = {}

def user(uid):
    db.execute("INSERT OR IGNORE INTO users(id) VALUES(?)", (uid,))
    db.commit()
    return db.execute(
        "SELECT coins,daily FROM users WHERE id=?", (uid,)
    ).fetchone()

def reward(uid, amount):
    user(uid)
    db.execute(
        "UPDATE users SET coins=coins+? WHERE id=?",
        (amount, uid)
    )
    db.commit()

def menu():
    kb = InlineKeyboardBuilder()
    buttons = [
        ("⭐ Баланс", "balance"),
        ("🎁 Ежедневный бонус", "daily"),
        ("🎮 Играть", "game"),
        ("📋 Задания", "tasks"),
        ("👥 Пригласить", "ref"),
        ("🏆 Рейтинг", "top")
    ]
    for title, data in buttons:
        kb.button(text=title, callback_data=data)
    kb.adjust(2, 2, 2)
    return kb.as_markup()

@dp.message(CommandStart())
async def start(message: Message):
    uid = message.from_user.id
    existed = db.execute(
        "SELECT id FROM users WHERE id=?", (uid,)
    ).fetchone()
    user(uid)

    args = message.text.split()
    if not existed and len(args) > 1 and args[1].isdigit():
        inviter = int(args[1])
        if inviter != uid and user(inviter):
            db.execute(
                "INSERT OR IGNORE INTO referrals VALUES(?,?)",
                (uid, inviter)
            )
            if db.execute(
                "SELECT changes()"
            ).fetchone()[0]:
                reward(inviter, 25)
            db.commit()

    await message.answer(
        "🌟 Добро пожаловать в StarFarm!\n\n"
        "Фарми монеты, играй и приглашай друзей!",
        reply_markup=menu()
    )

@dp.callback_query(F.data == "balance")
async def balance(call: CallbackQuery):
    coins, _ = user(call.from_user.id)
    await call.answer()
    await call.message.answer(
        f"⭐ Твой баланс: {coins} монет StarFarm"
    )

@dp.callback_query(F.data == "daily")
async def daily(call: CallbackQuery):
    uid = call.from_user.id
    coins, last = user(uid)
    today = str(date.today())

    if last == today:
        await call.answer("Бонус уже получен!", show_alert=True)
        return

    reward(uid, 10)
    db.execute(
        "UPDATE users SET daily=? WHERE id=?",
        (today, uid)
    )
    db.commit()
    await call.answer("+10 монет!", show_alert=True)

@dp.callback_query(F.data == "game")
async def game(call: CallbackQuery):
    kb = InlineKeyboardBuilder()
    for n in range(1, 4):
        kb.button(text=str(n), callback_data=f"guess:{n}")
    kb.adjust(3)
    games[call.from_user.id] = random.randint(1, 3)
    await call.answer()
    await call.message.answer(
        "🎮 Угадай число от 1 до 3!\n"
        "За правильный ответ +5 монет.",
        reply_markup=kb.as_markup()
    )

@dp.callback_query(F.data.startswith("guess:"))
async def guess(call: CallbackQuery):
    uid = call.from_user.id
    if uid not in games:
        await call.answer("Начни новую игру!", show_alert=True)
        return

    chosen = int(call.data.split(":")[1])
    answer = games.pop(uid)

    if chosen == answer:
        reward(uid, 5)
        await call.answer("Верно! +5 монет 🎉", show_alert=True)
    else:
        await call.answer(
            f"Не угадал! Ответ: {answer}",
            show_alert=True
        )

@dp.callback_query(F.data == "tasks")
async def tasks(call: CallbackQuery):
    await call.answer()
    if not CHANNEL:
        await call.message.answer(
            "📋 Задания пока не настроены."
        )
        return

    kb = InlineKeyboardBuilder()
    kb.button(
        text="📢 Открыть канал",
        url=f"https://t.me/{CHANNEL.lstrip('@')}"
    )
    kb.button(
        text="✅ Проверить подписку",
        callback_data="check"
    )
    kb.adjust(1)
    await call.message.answer(
        "Подпишись на канал и получи +20 монет!",
        reply_markup=kb.as_markup()
    )

@dp.callback_query(F.data == "check")
async def check(call: CallbackQuery):
    if not CHANNEL:
        await call.answer("Задание не настроено")
        return
    try:
        member = await bot.get_chat_member(
            CHANNEL, call.from_user.id
        )
        if member.status not in (
            "member", "administrator", "creator"
        ):
            await call.answer("Сначала подпишись!", show_alert=True)
            return

        uid = call.from_user.id
        claimed = db.execute(
            "SELECT 1 FROM claims WHERE uid=? AND task=?",
            (uid, "channel")
        ).fetchone()

        if claimed:
            await call.answer("Награда уже получена!")
            return

        db.execute(
            "INSERT INTO claims VALUES(?,?)",
            (uid, "channel")
        )
        db.commit()
        reward(uid, 20)
        await call.answer("+20 монет! 🎉", show_alert=True)
    except Exception:
        await call.answer(
            "Не удалось проверить подписку.",
            show_alert=True
        )

@dp.callback_query(F.data == "ref")
async def ref(call: CallbackQuery):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={call.from_user.id}"
    await call.answer()
    await call.message.answer(
        "👥 Приглашай друзей!\n"
        "За нового игрока +25 монет.\n\n"
        f"Твоя ссылка:\n{link}"
    )

@dp.callback_query(F.data == "top")
async def top(call: CallbackQuery):
    rows = db.execute(
        "SELECT id,coins FROM users ORDER BY coins DESC LIMIT 10"
    ).fetchall()
    text = "🏆 ТОП StarFarm\n\n"
    for i, (uid, coins) in enumerate(rows, 1):
        text += f"{i}. ID {uid} — ⭐ {coins}\n"
    await call.answer()
    await call.message.answer(text)

@dp.message(Command("grant"))
async def grant(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) != 3:
        await message.answer("/grant USER_ID AMOUNT")
        return
    try:
        uid, amount = int(parts[1]), int(parts[2])
        if amount <= 0:
            raise ValueError
        reward(uid, amount)
        await message.answer("✅ Начислено!")
    except ValueError:
        await message.answer("Неверные данные.")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
