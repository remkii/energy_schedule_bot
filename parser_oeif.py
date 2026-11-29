# from curl_cffi import requests
#
#
# def parse_oe_if(groups):
#     fact=[]
#     for group in groups:
#         try:
#             response = requests.get(f"https://be-svitlo.oe.if.ua/schedule-by-queue?queue={group}")
#         except Exception as e:
#             print(f"Error:{e} for group {group}")
#             continue
#         fact.append(response.json)
#
#     return fact
"""
Парсер Івано-Франківська (be-svitlo.oe.if.ua).

Задача: перекласти їхній формат у формат парсера ДТЕК:

    {
        "update": "27.11.2026 21:17",
        "data": {
            <timestamp півночі дня>: {
                "1.1": {"1": "yes", "2": "yes", ..., "24": "yes"},
                "1.2": {...},
            }
        }
    }

Статуси годин: "yes" (світло є), "no" (немає всю годину),
"first" (немає перші 30 хв), "second" (немає другі 30 хв).
Година "h" означає проміжок від (h-1):00 до h:00.
"""
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from curl_cffi import requests

TZ = ZoneInfo("Europe/Kyiv")
URL = "https://be-svitlo.oe.if.ua/schedule-by-queue"


# --- Крок 1. Дрібні допоміжні функції -------------------------------------

def to_minutes(time_str: str, is_end: bool = False) -> int:
    """"15:30" -> 930. Кінець "00:00" це кінець доби, тобто 1440."""
    h, m = map(int, time_str.split(":"))
    minutes = h * 60 + m
    if is_end and minutes == 0:
        return 24 * 60
    return minutes


def date_to_timestamp(date_str: str) -> int:
    """"28.11.2026" -> timestamp київської півночі цього дня."""
    day = datetime.strptime(date_str, "%d.%m.%Y").replace(tzinfo=TZ)
    return int(day.timestamp())


# --- Крок 2. Головне: інтервали -> 24 години ------------------------------

def intervals_to_hours(intervals: list) -> dict:
    """
    [{"from": "15:30", "to": "19:00", ...}, ...] -> {"1": "yes", ..., "24": "yes"}

    Ідея: розбиваємо добу на 48 півгодинних комірок, позначаємо ті, що
    потрапили у відключення, а потім склеюємо пари комірок в години.
    """
    cells = [False] * 48              # False = світло є, True = немає

    for item in intervals:
        start = to_minutes(item["from"]) // 30
        end = to_minutes(item["to"], is_end=True) // 30
        for i in range(start, end):
            cells[i] = True

    hours = {}
    for h in range(1, 25):
        first_half = cells[(h - 1) * 2]
        second_half = cells[(h - 1) * 2 + 1]
        if first_half and second_half:
            status = "no"
        elif first_half:
            status = "first"
        elif second_half:
            status = "second"
        else:
            status = "yes"
        hours[str(h)] = status
    return hours


# --- Крок 3. Запит до сайту ------------------------------------------------

def fetch_queue(group: str) -> list:
    response = requests.get(URL, params={"queue": group}, timeout=15)
    response.raise_for_status()
    return response.json()


# --- Крок 4. Збираємо все разом -------------------------------------------

def parse_oe_if(groups: list):
    data = {}          # {timestamp_дня: {група: {година: статус}}}
    created = []       # всі createdAt, щоб потім взяти найпізніший

    for group in groups:
        try:
            days = fetch_queue(group)
        except Exception:
            # Група не відповіла: НЕ додаємо її в результат, щоб у БД
            # лишився попередній графік, а не "світло є".
            logging.exception("OE IF: не вдалося завантажити групу %s", group)
            continue

        for day in days:
            ts = date_to_timestamp(day["eventDate"])
            intervals = day.get("queues", {}).get(group, [])   # порожньо = немає відключень
            data.setdefault(ts, {})[group] = intervals_to_hours(intervals)
            created.append(datetime.strptime(day["createdAt"], "%d.%m.%Y %H:%M"))

        time.sleep(0.5)    # не довбемо сайт запитами підряд

    if not data:
        return None        # нічого не отримали, нехай викликач пропустить цикл

    return {
        "update": max(created).strftime("%d.%m.%Y %H:%M"),
        "data": data,
    }


# --- Швидка перевірка: python parser_oeif.py --------------------------------

if __name__ == "__main__":
    sample = [
        {"from": "10:00", "to": "12:00"},
        {"from": "15:30", "to": "19:00"},
    ]
    result = intervals_to_hours(sample)
    print({h: s for h, s in result.items() if s != "yes"})
    # Очікується: {'11': 'no', '12': 'no', '16': 'second',
    #              '17': 'no', '18': 'no', '19': 'no'}