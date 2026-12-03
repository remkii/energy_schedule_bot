import asyncio
import logging
import os

from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart, Command
from dotenv import load_dotenv
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from aiogram import Bot, Dispatcher, F, types

from models import create_db, save_user, get_user, get_schedule_by_group_and_region, delete_junk_from_schedule, \
    delete_junk_from_notifications, get_user_notifications, save_user_notifications
from saver_data import save_schedule_data
from selector import select_parser, REGIONS
from services import get_current_status
from telegram_sender import start_broadcast, format_schedule_to_send, create_notification

load_dotenv()
create_db()
TOKEN = os.getenv('BOT_TOKEN')
INTERVAL = 300
dp = Dispatcher()
NOTIFICATION_OPTIONS = [
    ("off:5", "За 5 хв до вимкнення"),
    ("off:15", "За 15 хв до вимкнення"),
    ("off:30", "За 30 хв до вимкнення"),
    #("off:3000", "За 3000 хв до вимкнення"),
    ("on:5", "За 5 хв до ввімкнення"),
    ("on:15", "За 15 хв до ввімкнення"),
    ("on:30", "За 30 хв до ввімкнення"),
]


async def update_loop(bot):
    while True:
        try:
            changed = await asyncio.to_thread(save_schedule_data)
            if changed:
                await start_broadcast(bot, changed)
        except Exception:
            logging.exception("Помилка оновлення графіка")
        deleted = await asyncio.to_thread(delete_junk_from_schedule)
        if deleted:
            print(f"Видалено {deleted} старих записів.")
        await asyncio.sleep(INTERVAL)


async def notification_loop(bot):
    while True:
        try:
            await create_notification(bot)
        except Exception:
            logging.exception("Помилка відправки сповіщень")
        deleted = await asyncio.to_thread(delete_junk_from_notifications)
        if deleted:
            print(f"Видалено {deleted} старих сповіщень.")
        await asyncio.sleep(60)


def get_main_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.button(text="Графік вимкнень 📅")
    builder.button(text="Змінити регіон/чергу ⚙️")
    builder.button(text="Нагадування 🔔")
    builder.adjust(1, 2)
    return builder.as_markup(
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Оберіть дію з меню..."
    )


def get_notification_menu(active_settings: set[str]):
    builder = InlineKeyboardBuilder()
    for code, label in NOTIFICATION_OPTIONS:
        mark = "✅" if code in active_settings else "⬜️"
        builder.button(
            text=f"{mark}{label}",
            callback_data=f"toggle_notify:{code}"
        )
    builder.button(text="💾 Готово", callback_data="notify_done")
    builder.adjust(1)

    return builder.as_markup()


@dp.message(F.text == "Нагадування 🔔")
async def show_notifications_menu(message: Message):
    active = get_user_notifications(message.from_user.id)

    await message.answer(
        "🔔 <b>Налаштування сповіщень</b>\n"
        "Оберіть, за скільки хвилин попереджати про зміну стану світла:\n"
        "<i>Можна вибрати декілька сповіщень</i>",
        reply_markup=get_notification_menu(active),
    )

@dp.callback_query(F.data.startswith("toggle_notify:"))
async def toggle_notification(callback: CallbackQuery):
    code = callback.data.removeprefix("toggle_notify:")
    user_id = callback.from_user.id

    active = get_user_notifications(user_id)
    if code in active:
        active.remove(code)
    else:
        active.add(code)
    save_user_notifications(user_id, active)
    await callback.message.edit_reply_markup(
        reply_markup=get_notification_menu(active),
    )
    await callback.answer()

@dp.callback_query(F.data == "notify_done")
async def close_notifications_menu(callback: CallbackQuery):
    await callback.answer("Налаштування збережено!")
    await callback.message.edit_text("✅ Налаштування сповіщень збережено.")

async def set_main_menu(bot):
    main_menu_commands = [
        types.BotCommand(
            command="start", description="🚀 Запустити бота/Реєстрація"
        ),
        types.BotCommand(
            command="graph", description="📋 Показати мій графік вимкнень"
        ),
        types.BotCommand(
            command="settings", description="⚙️ Змінити регіон чи чергу"
        ),
    ]
    await bot.set_my_commands(main_menu_commands)


@dp.message(CommandStart())
async def start(message: Message):
    user_data = get_user(message.chat.id)
    if user_data:
        await message.answer(
            "Оберіть потрібну дію в меню нижче 👇",
            reply_markup=get_main_keyboard(),
        )
        return
    await message.answer("Привіт! ⚡\n"
                         "Я допоможу стежити за відключеннями електроенергії.\n\n"
                         "Оберіть свій регіон:\n\n"
                         "<i>Регіони будуть додаватись поступово. Якщо вашого ще немає — не хвилюйтесь, ми вже працюємо над цим! ⚡</i>"
                         , reply_markup=region_keyboard()
                         )


@dp.message(Command("settings"))
@dp.message(F.text == "Змінити регіон/чергу ⚙️")
async def settings(message: Message):
    await message.answer(
        "Оберіть свій регіон:\n\n"
        "<i>Регіони будуть додаватись поступово. Якщо вашого ще немає — не хвилюйтесь, ми вже працюємо над цим! ⚡</i>",
        reply_markup=region_keyboard(),
    )


def build_graph_text(user_id: int) -> str | None:
    user_data = get_user(user_id)
    if not user_data:
        return None
    region, group = user_data
    schedule = get_schedule_by_group_and_region(region=region, group_name=group)
    return (
        f"<b>⚡ Графік вимкнень для черги {group.removeprefix('GPV')}</b>\n\n"
        f"<i>{get_current_status(schedule)}</i>\n\n"
        f"{format_schedule_to_send(schedule)}"
    )

@dp.message(Command("graph"))
@dp.message(F.text == "Графік вимкнень 📅")
async def graph(message: Message):
    text = build_graph_text(message.chat.id)
    if not text:
        await message.answer("Ви ще не обрали регіон та чергу. Натисніть /start для налаштування ⚙️")
        return

    await message.answer(text, reply_markup=refresh())

@dp.callback_query(F.data == "refresh")
async def on_refresh(callback: CallbackQuery):
    text = build_graph_text(callback.from_user.id)
    if not text:
        await callback.answer("Спочатку оберіть регіон та чергу через /start ⚙️", show_alert=True)
        return

    try:
        await callback.message.edit_text(text, reply_markup=refresh())
        await callback.answer("Оновлено ✅")
    except TelegramBadRequest as e:
        if "message is not modified" in str(e):
            await callback.answer("Дані вже актуальні ✅")
        else:
            raise

def refresh():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Оновити", callback_data="refresh")
    return builder.as_markup()


def region_keyboard():
    kb = InlineKeyboardBuilder()
    for code, info in REGIONS.items():
        kb.button(text=info["name"], callback_data=f"region:{code}")
    return kb.as_markup()


@dp.callback_query(F.data.startswith("region:"))
async def on_region(callback: CallbackQuery):
    region = callback.data.split(":")[1]
    await callback.answer()
    await callback.message.edit_text(f"Регіон обрано: {REGIONS[region]['name']}\n\n"
                                     f"Оберіть свою группу вимкнень:\n"
                                     , reply_markup=group_keyboard(region))
    # f"<a href = https://svitlo.oe.if.ua/> Дізнатися свою чергу</a>"


@dp.callback_query(F.data.startswith("group:"))
async def on_group(callback: CallbackQuery):
    _, region, group = callback.data.split(":")
    save_user(callback.from_user.id, region, group)
    await callback.answer()
    await callback.message.edit_text(f"Готово! Ваша черга: {group.removeprefix("GPV")} ✅")
    save_user_notifications(callback.from_user.id, {"off:15"})
    await callback.message.answer(
        "Оберіть потрібну дію в меню нижче 👇",
        reply_markup=get_main_keyboard(),
    )


def group_keyboard(region):
    kb = InlineKeyboardBuilder()
    for group in REGIONS[region]["groups"]:
        kb.button(text=f"Черга {group.removeprefix("GPV")}", callback_data=f"group:{region}:{group}")
    kb.adjust(2)
    return kb.as_markup()


async def main():
    if not TOKEN:
        raise RuntimeError('BOT_TOKEN environment variable is not set')
    bot = Bot(
        token=TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    await set_main_menu(bot)
    tasks = [
        asyncio.create_task(update_loop(bot)),
        asyncio.create_task(notification_loop(bot)),
    ]
    try:
        await dp.start_polling(bot)
    finally:
        for t in tasks:
            t.cancel()
        await bot.session.close()


if __name__ == '__main__':
    asyncio.run(main())
