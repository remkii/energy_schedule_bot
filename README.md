# ⚡ Energy Schedule Bot

A Telegram bot that tracks scheduled power outages in Ukraine. Choose your region and outage queue once, then get notified when your schedule changes and shortly before the power goes off or comes back.

**Try it:** [@shopografiku_bot](https://t.me/shopografiku_bot)

| Region | Source | How it's collected |
|---|---|---|
| Kyiv Oblast | DTEK Kyiv Regional Networks | Browser automation (Playwright), the site is protected by anti-bot checks |
| Ivano-Frankivsk Oblast | Oblenergo public JSON API | Plain HTTP requests |

> **Status:** MVP, actively developed.

![img_1.png](img_1.png)
## Features

- **Region and queue selection** through inline menus; the choice is stored per user
- **Persistent main menu** (schedule, change region/queue, reminders) plus `/start`, `/graph` and `/settings` commands
- **Schedule view**
  - a status line: power is on / off, with a countdown to the next change
  - **Today** and **Tomorrow** blocks with dates, interval durations and total time without power
  - intervals that already passed are hidden; an outage crossing midnight is one interval
  - the Tomorrow block appears as soon as the schedule for it is published
- **🔄 Refresh button** that edits the message in place and handles Telegram's "message is not modified" case
- **Update notifications only for what changed**: only users of the affected queue are messaged, and a newly published schedule is announced differently from an update
- **Configurable reminders** per user: before an outage starts and before the power returns, at 5 / 15 / 30 minutes, any combination, each sent once per event
- **Background loops** for schedule updates (every 5 minutes) and reminders (every minute), with errors logged instead of stopping the bot
- **Broadcast safety**: limited concurrency, Telegram `RetryAfter` handling, blocked users don't break a broadcast
- **Housekeeping**: outdated schedules and sent-reminder records are cleaned up automatically; the DB schema is versioned with `PRAGMA user_version`

Example message:

```
⚡ Графік вимкнень для черги 1.2

🟢 Світло є • До відключення: 2 год 15 хв (о 16:00)

📅 Сьогодні (29.11) • 4 год без світла
🔌 16:00 – 20:00 (4 год)

📅 Завтра (30.11) • 6 год без світла
🔌 09:00 – 12:00 (3 год)
🔌 18:00 – 21:00 (3 год)

🕒 Оновлено: 29.11.2026 12:37
```

## Tech stack

- Python 3.12+, `asyncio`
- [aiogram 3](https://docs.aiogram.dev/): Telegram bot framework (HTML parse mode)
- [Playwright](https://playwright.dev/python/): loading the DTEK site
- `curl_cffi`: HTTP client for the Oblenergo JSON API
- SQLite (`sqlite3`): users, schedules, reminder settings, sent reminders
- `python-dotenv`, `tzdata`: configuration and time zones (Europe/Kyiv)

## How it works

```
 DTEK website                Oblenergo JSON API
      │ Playwright                  │ HTTP
 ┌────▼───────┐              ┌──────▼──────┐
 │ parser_dtek│              │ parser_oeif │    one adapter per region,
 └────┬───────┘              └──────┬──────┘    same output format
      └──────────────┬──────────────┘
                     │ common format
              ┌──────▼───────┐         ┌────────────────────┐
              │ saver_data   ├────────►│       SQLite       │
              │ (diff vs DB) │         │ users              │
              └──────┬───────┘         │ schedules          │
                     │ changed queues  │ user_notifications │
              ┌──────▼───────┐         │ notifications      │
              │  broadcast   │         └─────────▲──────────┘
              └──────────────┘                   │
                                      ┌──────────┴───────────┐
                                      │ reminder loop (60 s) │ reads DB only
                                      └──────────────────────┘
```

1. **Update loop** (every 5 minutes): each region's parser fetches the schedule, `saver_data` compares it with the database (one row per `region + queue + day`) and returns only the queues that changed, and the broadcast goes to the users of those queues.
2. **Reminder loop** (every minute): reads only the database, computes outage start and end times from the stored schedule and sends a reminder when an event enters a user's chosen window. Each reminder is recorded per `(user, event time, type)` so it is sent once.
3. **Common data format.** Every region adapter returns the same structure, so storage, change detection, reminders and message formatting don't depend on the source:
   ```
   {"update": "<source timestamp>",
    "data": {<midnight timestamp of the day>: {<queue>: {"1".."24": status}}}}
   ```
   Hour statuses: `yes` (power on), `no` (off the whole hour), `first` / `second` (off the first / second half of the hour).
4. **Ivano-Frankivsk adapter.** The API returns intervals like `15:30–19:00`, so the adapter splits the day into 48 half-hour cells, marks the cells covered by outages and folds them into the hourly statuses above.
5. **`services.py`** turns stored hourly statuses back into absolute intervals (merging neighbours across midnight) and builds the status line and the Today / Tomorrow text.

## Project structure

```
.
├── main.py             # bot setup, handlers, menus, background loops
├── models.py           # SQLite schema, migrations and queries
├── services.py         # interval logic and message formatting
├── parser_dtek.py      # Kyiv Oblast scraper (Playwright)
├── parser_oeif.py      # Ivano-Frankivsk Oblast adapter (JSON API)
├── selector.py         # region registry and parser selection
├── saver_data.py       # saves schedules, detects changes
├── telegram_sender.py  # broadcasts and reminders
├── requirements.txt
├── LICENSE
└── .gitignore
```

## Getting started

### Requirements

- Python 3.12+
- A bot token from [@BotFather](https://t.me/BotFather)

### Installation

```bash
git clone https://github.com/remkii/energy_schedule_bot.git
cd energy_schedule_bot

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium
```

### Configuration

Create a `.env` file in the project root:

```
BOT_TOKEN=your_telegram_bot_token
# optional: where the SQLite file lives (default: users_data.db)
DB_PATH=data/users_data.db
```

### Run

```bash
python main.py
```

The database and its tables are created automatically on the first run.

## Deployment notes

- **Persistent storage.** SQLite is a single file. On a container platform, mount a persistent volume and point `DB_PATH` at it, otherwise users and settings are lost on every redeploy.
- **Playwright needs system libraries** (fonts, `libnss3` and others) in addition to the browser itself. Use `playwright install --with-deps chromium` or the official `mcr.microsoft.com/playwright/python` Docker image, with the image tag matching the pinned `playwright` version.

## Adding a new region

1. Write a parser adapter that returns the common format described above.
2. Add the region (code, display name, list of queues) to `REGIONS` in `selector.py` and route it in `select_parser`.
3. The region appears in the bot menu automatically.

## Roadmap

- [ ] Address lookup to determine the queue automatically
- [ ] Quiet hours for reminders
- [ ] Schedule as an image
- [ ] Tests for interval merging and schedule conversion
- [ ] Dockerfile and deployment guide
- [ ] More regions

## Disclaimer

This is an unofficial project and is not affiliated with any utility company. Schedules come from public websites and may be delayed or change without notice. The bot polls the sources at a low frequency; please respect the terms of use of the sites you scrape.

## License

MIT, see [LICENSE](LICENSE).