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
from services import get_current_status, format_schedule_to_send
from services import get_outages, upcoming, format_duration, day_start, get_current_status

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
                title = f"<b>🆕 Додано новий графік для черги {label}:</b>"
            else:
                title = f"<b>🔄 Оновлено графік для черги {label}:</b>"
            status_line = get_current_status(schedule)
            message_text = f"{title}\n\n<i>{status_line}</i>\n\n{format_schedule_to_send(schedule)}"
            tasks = [send_single_notification(bot, user_id, message_text) for user_id in user_ids]
            result = await asyncio.gather(*tasks)
            success_count = sum(1 for r in result if r)
            print(f"Successfully sended to {success_count}/{len(user_ids)} users")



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

