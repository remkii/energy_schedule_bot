import asyncio
import json
from collections import defaultdict

from datetime import datetime

from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramRetryAfter, TelegramForbiddenError

from models import get_users_by_group_and_region, get_schedule_by_group_and_region, check_is_sended, add_notification
from selector import REGIONS

MAX_CONCURRENT_REQUESTS = 25
semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)


async def send_single_notification(bot, user_id, text):
    async with semaphore:
        try:
            await bot.send_message(user_id, text)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
            return await send_single_notification(bot, user_id, text)
        except TelegramForbiddenError:
            print(f"User {user_id} blocked bot")
            return False
        except Exception as e:
            print(f"Error with sending message to {user_id}: {e}")
            return False


async def start_broadcast(bot, changed):
    for region, groups in changed.items():
        for group, days in groups.items():
            user_ids = get_users_by_group_and_region(region, group)
            if not user_ids:
                continue
            schedule = get_schedule_by_group_and_region(region=region, group_name=group)
            label = group.removeprefix("GPV")
            if all(status == "new" for status in days.values()):
                title = f"🆕Додано новий графік для черги {label}"
            else:
                title = f"🔄Оновлено графік для черги {label}"
            message_text = f"{title}\n{format_schedule_to_send(schedule)}"
            tasks = [send_single_notification(bot, user_id, message_text) for user_id in user_ids]
            result = await asyncio.gather(*tasks)
            success_count = sum(1 for r in result if r)
            print(f"Successfully sended to {success_count}/{len(user_ids)} users")


def get_outages(rows):
    segs = []
    for day, slots_json, *_ in rows:
        slots = json.loads(slots_json)
        for h in range(1, 25):
            start = day + (h - 1) * 3600
            status = slots.get(str(h), "yes")
            if status == "no":
                a, b = start, start + 3600
            elif status == "first":
                a, b = start, start + 1800
            elif status == "second":
                a, b = start + 1800, start + 3600
            else:
                continue
            if segs and segs[-1][1] == a:
                segs[-1][1] = b
            else:
                segs.append([a, b])
    return segs


def upcoming(segs, now=None):
    now = now or datetime.now().timestamp()
    return [s for s in segs if s[1] > now]


def format_duration(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return f"{hours} год {minutes} хв"
    elif hours:
        return f"{hours} год"
    return f"{minutes} хв"


def format_schedule_to_send(rows):
    tz = ZoneInfo("Europe/Kyiv")
    fmt = lambda ts: datetime.fromtimestamp(ts, tz).strftime("%H:%M")
    days_data = defaultdict(list)
    for row in rows:
        day_timestamp = int(row[0])
        date_str = datetime.fromtimestamp(day_timestamp, ZoneInfo("Europe/Kyiv")).strftime("%d.%m")
        days_data[date_str].append((day_timestamp, *row[1:]))

    parts = []
    for date_str, day_rows in days_data.items():
        all_segs = get_outages(day_rows)
        segs = upcoming(all_segs)
        body = "\n".join(
            f"<blockquote>🔌 <b>{fmt(i[0])} – {fmt(i[1])}</b>  — (<i>на {format_duration(i[1] - i[0])}</i>)</blockquote>"
            for i in segs) or "<blockquote>Відключень немає ✅</blockquote>"
        parts.append(f"📅 {date_str}\n{body}")

    return "\n\n".join(parts)


async def create_notification(bot):
    now = datetime.now().timestamp()
    for region in REGIONS:
        for group in REGIONS[region]["groups"]:
            user_ids = get_users_by_group_and_region(region, group)
            if not user_ids:
                # print("No users found for region " + region + " and group " + group)
                continue
            schedule = get_schedule_by_group_and_region(region=region, group_name=group)

            all_segs = get_outages(schedule)
            for s in all_segs:
                diff = s[0] - now
                diff_minutes = diff / 60
                if 0 < diff_minutes <= 15:
                    if not check_is_sended(region=region, group_name=group, start_time=int(s[0])):
                        message_text = f"Через {int(diff_minutes)} хвилин планується вимкнення для вашої черги {group.removeprefix("GPV")}."
                        tasks = [send_single_notification(bot, user_id, message_text) for user_id in user_ids]
                        add_notification(region, group, s[0])
                        result = await asyncio.gather(*tasks)
                        success_count = sum(1 for r in result if r)
                        print(f"Successfully sended to {success_count}/{len(user_ids)} users")
