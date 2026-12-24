<div align="center">

# 🎬 TikTok Downloader Bot

**Send a TikTok link. Get the video in your Telegram chat.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white)
![Downloader](https://img.shields.io/badge/Powered%20by-yt--dlp-222222)

</div>

---

## ✨ Features

- **Single downloads** — Send a video link with `/video`.
- **Multiple downloads** — Submit two or more links with `/videomult`.
- **Private access** — Only configured Telegram user IDs can use the bot.
- **Automatic cleanup** — Temporary video files are removed after processing.
- **Size checks** — Videos over 50 MB are not sent.

## 🚀 Quick start

### 1. Install dependencies

Use Python 3.10 or later. Open a terminal in the project directory and run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate the environment with `.venv\Scripts\activate` in Command Prompt.

### 2. Configure the bot

Create a `.env` file in the project directory.

```dotenv
TOKEN=your_telegram_bot_token
ID_TELEGRAM=123456789
COOKIES=
```

| Variable | Description |
| --- | --- |
| `TOKEN` | Token issued by Telegram for your bot. |
| `ID_TELEGRAM` | Allowed user IDs, separated by commas if there are several. |
| `COOKIES` | Optional path to a cookie file supported by `yt-dlp`. |

### 3. Start the bot

```bash
python bot.py
```

Open your bot in Telegram and send `/start` to see the instructions.

## 💬 Commands

| Command | What it does |
| --- | --- |
| `/start` | Shows the welcome message. |
| `/video URL` | Downloads and sends one video. |
| `/videomult URL1 URL2` | Downloads multiple videos from space-separated links. |

### Examples

```text
/video https://www.tiktok.com/@creator/video/123456789
/videomult https://example.com/video1 https://example.com/video2
```

The example URLs are placeholders. Replace them with video links you are authorized to download.

## 📁 Project structure

```text
.
├── bot.py             # Telegram commands and video delivery
├── downloader.py      # Download logic using yt-dlp
├── config.py          # Environment settings and temporary directory
└── requirements.txt   # Python dependencies
```

Downloaded files are stored in `temp/` while the bot processes them.

## 🔒 Configuration tips

- Keep `.env`, bot tokens, and cookie files private.
- Use comma-separated IDs such as `123456789,987654321` to allow multiple users.
- The bot applies a 50 MB limit to each video.

---

<div align="center">
  <sub>Built with Python, python-telegram-bot, and yt-dlp.</sub>
</div>
