from datetime import date, datetime


# now = datetime.now(ZoneInfo("Europe/Kyiv"))
#     midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
#     cutoff = int((midnight-timedelta(days=keep_days)).timestamp())

def notification():
    now = datetime.now(ZoneInfo("Europe/Kyiv"))
    cutoff = int((now-timedelta(hours=1)).timestamp())