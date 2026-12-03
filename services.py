import html
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Kyiv")


def get_current_status(rows):
    all_segs = get_outages(rows)
    now = int(datetime.now().timestamp())
    fmt = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%H:%M")
    label = f"🟢 Найближчим часом вимкнень не планується"
    if not all_segs:
        return label
    for start_ts, end_ts in all_segs:
        if end_ts<now:
            continue
        if start_ts <= now < end_ts:
            diff = end_ts - now
            time_left = format_duration(diff)
            label = f"🔴 Світла немає • Увімкнуть через: {time_left} (о {fmt(end_ts)})"
            break
        elif start_ts > now:
            diff = start_ts - now
            time_left = format_duration(diff)
            label = f"🟢 Світло є • До відключення: {time_left} (о {fmt(start_ts)})"
            break

    return label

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
