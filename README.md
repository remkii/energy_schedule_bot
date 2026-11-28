# ⚡ Power Outage Telegram Bot

A Telegram bot that tracks scheduled power outages in Ukraine and notifies users when their schedule changes or an outage is about to start.

Currently supports **Kyiv Oblast** (DTEK Kyiv Regional Networks). Support for more regions is designed in and in progress (Ivano-Frankivsk Oblast next).

> **Status:** MVP, actively developed. Link: https://t.me/shopografiku_bot

![img.png](img.png)<!-- Add a screenshot or GIF of the bot here -->
<!-- ![Demo](docs/demo.png) -->

## Features

- **Region and queue selection** through an inline-keyboard menu; the choice is stored per user
- **Automatic schedule updates** every 5 minutes by scraping the utility's website
- **Change detection**: users get a message only when the schedule for *their* queue actually changes
- **15-minute reminders** before an outage starts, sent once per outage
- **Current schedule view** that hides intervals that have already passed and merges outages that cross midnight into one interval
- **Automatic cleanup** of outdated schedules and sent-notification records
- **Resilient background loops**: a site failure is logged and retried, it doesn't stop the bot
- **Handles blocked users and Telegram rate limits** during broadcasts

## Tech stack

- Python 3, `asyncio`
- [aiogram 3](https://docs.aiogram.dev/) for the Telegram bot
- [Playwright](https://playwright.dev/python/) to load the source site, which is protected by anti-bot checks
- SQLite (`sqlite3`) for users, schedules and sent reminders
- `python-dotenv` for configuration

## How it works

```
            ┌────────────────────┐
            │   Utility website  │
            └─────────┬──────────┘
                      │ scrape (every 5 min)
              ┌───────▼────────┐
              │ parser adapter │  one per region, same output format
              └───────┬────────┘
                      │ normalized schedule
              ┌───────▼────────┐        ┌──────────────┐
              │  saver_data    ├───────►│   SQLite     │
              │ (diff vs. DB)  │        │ users        │
              └───────┬────────┘        │ schedules    │
                      │ changed groups  │ notifications│
              ┌───────▼────────┐        └──────▲───────┘
              │ broadcast      │               │
              └────────────────┘     ┌─────────┴────────┐
                                     │ reminder loop    │ (every 60 s, DB only)
                                     └──────────────────┘
```

1. A background loop fetches the schedule for each configured region.
2. The result is compared with what is stored in the database, one row per `(region, queue, day)`. Only the queues that changed trigger a broadcast.
3. A second loop runs every minute, reads only the database, finds outages starting within the next 15 minutes and sends a reminder once per outage.
4. Each region has its own parser adapter that returns data in a shared format, so the storage, broadcast and reminder code doesn't depend on the source site.

## Project structure

```
.
├── main.py             # bot setup, handlers, background loops
├── models.py           # SQLite schema and queries
├── parser_dtek.py      # DTEK (Kyiv Oblast) scraper
├── selector.py         # region registry and parser selection
├── saver_data.py       # saves schedules, detects changes
├── telegram_sender.py  # broadcasts and reminders
├── requirements.txt
└── .env.example
```

## Getting started

### Requirements

- Python 3.11+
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

Copy `.env.example` to `.env` and set your token:

```
BOT_TOKEN=your_telegram_bot_token
```

### Run

```bash
python main.py
```

The SQLite database file is created automatically on the first run.

## Adding a new region

1. Write a parser adapter that returns the same structure as the existing one:
   ```
   {"update": "<source timestamp>", "data": {<day timestamp>: {<queue>: {"1".."24": status}}}}
   ```
2. Register the region (code, display name, list of queues) in the registry in `selector.py` and route it in `select_parser`.
3. The region appears in the bot menu automatically.

## Roadmap

- [ ] Ivano-Frankivsk Oblast support
- [ ] Address lookup to determine the queue automatically
- [ ] Notification on outage end / power restored
- [ ] Per-user reminder time and quiet hours
- [ ] Deployment guide (systemd / Docker)
- [ ] Tests for schedule parsing and interval merging

## Disclaimer

This is an unofficial project and is not affiliated with any utility company. Schedules are taken from public websites and may be delayed or change without notice. The bot polls sources at a low frequency; please respect the terms of use of the sites you scrape.

## License

MIT, see [LICENSE](LICENSE). <!-- or replace with the license you choose -->