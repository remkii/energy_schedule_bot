import asyncio
import html
import json
from collections import defaultdict

from datetime import datetime, timedelta

from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramRetryAfter, TelegramForbiddenError

from models import get_users_by_group_and_region, get_schedule_by_group_and_region, check_is_sended, add_notification, \
    get_user_notifications
from selector import REGIONS

MAX_CONCURRENT_REQUESTS = 25
semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
TZ = ZoneInfo("Europe/Kyiv")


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
                title = f"<b>🆕Додано новий графік для черги {label}:</b>"
            else:
                title = f"<b>🔄Оновлено графік для черги {label}:</b>"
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


def day_start(offset=0):
    now = datetime.now(TZ)
    d = (now + timedelta(days=offset)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(d.timestamp())


def format_day(title, row):
    if row is None:
        return None
    all_segs = get_outages([row])
    if not all_segs:
        return f"{title}\n<blockquote>Відключень немає✅</blockquote>"
    segs = upcoming(all_segs)
    if not segs:
        return f"{title}\n<blockquote>Більше відключень немає✅</blockquote>"

    fmt = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%H:%M")
    total = format_duration(sum(i[1] - i[0] for i in segs))
    lines = "\n".join(
        f"<blockquote>🔌 <b>{fmt(i[0])} – {fmt(i[1])}</b> <i>({format_duration(i[1] - i[0])})</i></blockquote>"
        for i in segs
    )
    return f"<b>{title}</b> • <i>{total} без світла</i>\n{lines}"


def format_schedule_to_send(rows):
    if not rows:
        return "<blockquote>Графіків наразі немає 📭</blockquote>"

    by_day = {row[0]: row for row in rows}
    parts = []

    for name, offset in (("📅 Сьогодні", 0), ("📅 Завтра", 1)):
        ts = day_start(offset)
        date = datetime.fromtimestamp(ts, TZ).strftime("%d.%m")
        formatting = format_day(f"{name} ({date})", by_day.get(ts))
        if formatting:
            parts.append(formatting)

    if not parts:
        return "<blockquote>Графіків наразі немає 📭</blockquote>"

    text = "\n\n".join(parts)


    site_update = next((row[2] for row in rows if row[2]), None)
    if site_update:
        text += f"\n\n<i>🕒 Оновлено: {html.escape(str(site_update))}</i>"

    return text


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
            if not all_segs:
                continue
            users_prefs = {
                uid: get_user_notifications(uid) for uid in user_ids
            }
            tasks = []
            for start_ts,end_ts in all_segs:
                events=[("off",start_ts,"вимкнення"),("on",end_ts,"ввімкнення")]
                for event_type,event_ts,action_word in events:
                    diff_minutes = (event_ts - now) / 60
                    if diff_minutes <= 0:
                        continue
                    for uid,prefs in users_prefs.items():
                        for code in prefs:
                            p_type,p_mins_str=code.split(":")
                            if p_type!=event_type:
                                continue
                            target_mins = int(p_mins_str)
                            # if target_mins == 3000:
                            #     is_time = diff_minutes > 0
                            # else:
                            is_time = (target_mins - 1) < diff_minutes <= target_mins

                            if is_time:
                                if not check_is_sended(user_id=uid,event_time=int(event_ts),code=code):
                                    mins_left = max(1,round(diff_minutes))
                                    text= (f"⚡ Через <b>{mins_left} хв</b>"
                                        f" планується {action_word} для вашої"
                                        f" черги <b>{group.removeprefix('GPV')}</b>.")
                                    tasks.append(send_single_notification(bot,uid,text))
                                    add_notification(uid,int(event_ts),code)
            if tasks:
                results=await asyncio.gather(*tasks)
                success_count = sum(1 for r in results if r)
                print(f"[{region} {group}] Відправлено {success_count}/{len(tasks)}"
                    " сповіщень")

