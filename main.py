import asyncio
import logging
import os

from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from dotenv import load_dotenv
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram import Bot, Dispatcher, F, types

from models import create_db, save_user, get_user, get_schedule_by_group_and_region, delete_junk_from_schedule, \
    delete_junk_from_notifications
from saver_data import save_schedule_data
from selector import select_parser, REGIONS
from telegram_sender import start_broadcast, format_schedule_to_send, create_notification

load_dotenv()
create_db()
TOKEN = os.getenv('BOT_TOKEN')
INTERVAL = 300
dp = Dispatcher()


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
    await message.answer("Привіт! ⚡\n"
                         "Я допоможу стежити за відключеннями електроенергії.\n\n"
                         "Оберіть свій регіон:", reply_markup=region_keyboard()
                         )


@dp.message(Command("settings"))
async def settings(message: Message):
    await message.answer("Оберіть свій регіон:", reply_markup=region_keyboard())


@dp.message(Command("graph"))
async def graph(message: Message):
    user_data = get_user(message.chat.id)
    if not user_data:
        await message.answer("Ви ще не обрали регіон та чергу. Натисніть /start для налаштування ⚙️")
        return

    region, group = user_data
    schedule = get_schedule_by_group_and_region(region=region, group_name=group)
    await message.answer(
        f"<b>⚡ Графік вимкнень для черги {group.removeprefix('GPV')}</b>\n\n"
        f"{format_schedule_to_send(schedule)}"
    )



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
                                     f"Оберіть свою группу вимкнень:", reply_markup=group_keyboard(region))


@dp.callback_query(F.data.startswith("group:"))
async def on_group(callback: CallbackQuery):
    _, region, group = callback.data.split(":")
    save_user(callback.from_user.id, region, group)
    await callback.answer()
    await callback.message.edit_text(f"Готово! Ваша черга: {group.removeprefix("GPV")} ✅")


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
