<div align="center">

# 🎬 Social Downloader Bot

**Download TikTok videos and authorized Instagram content from Telegram.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white)
![yt-dlp](https://img.shields.io/badge/yt--dlp-Downloads-222222)
![gallery-dl](https://img.shields.io/badge/gallery--dl-Photo%20posts-6D5DFB)
![Instaloader](https://img.shields.io/badge/Instaloader-Instagram-E1306C)

</div>

---

## ✨ Features

- **TikTok videos** — Download one video or submit multiple links.
- **TikTok posts and covers** — Save a video or photo post, or the cover of a video.
- **Instagram content** — Download posts, profile pictures and information, highlights, or active stories available to the configured account.
- **Highlight covers** — Download only the cover images from available Instagram highlights.
- **Session selection** — Use a default Netscape cookie file or select a named Instagram session.
- **Private access** — Only configured Telegram IDs can use the bot. Instagram downloads are available in private chats only.
- **Interactive menu** — Browse TikTok and Instagram guides with inline buttons using `/start` or `/help`.
- **Consistent updates** — Clear status messages show download progress, warnings, and results.
- **Image archives** — Instagram images are bundled into ZIP files, split into multiple archives when needed.
- **Temporary storage** — Files are removed after the request finishes. Files over 50 MB are skipped.

## 🚀 Quick start

### 1. Install dependencies

Use Python 3.10 or later. From the project directory, run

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
INSTAGRAM_COOKIES=cookies.txt
```

| Variable | Description |
| --- | --- |
| `TOKEN` | Telegram bot token. |
| `ID_TELEGRAM` | Allowed Telegram IDs, separated by commas. |
| `COOKIES` | Optional cookie file path for yt-dlp. |
| `INSTAGRAM_COOKIES` | Default Instagram Netscape cookie file. Relative paths are resolved from the project directory. |

### 3. Add an Instagram session

Place your own valid Netscape-format cookie file at `cookies.txt`, or set `INSTAGRAM_COOKIES` to its path. It must include Instagram cookies named `sessionid`, `csrftoken`, and `ds_user_id`.

Each file represents one Instagram account. For additional accounts, place separate files in `sessions/`, for example `sessions/work.txt`. Select one by its filename without the extension when using the command.

The bot checks the session with Instagram before downloading. Expired sessions must be replaced with a valid cookie file. Telegram login does not create an Instagram session.

### 4. Start the bot

```bash
python bot.py
```

Open the bot in Telegram and send `/start` or `/help` to open the interactive menu. Use the buttons to browse each platform's guide.

## 💬 Commands

| Command | What it does |
| --- | --- |
| `/start` | Shows the welcome message. |
| `/help` | Opens the interactive command guide. |
| `/video URL` | Downloads and sends one video. |
| `/videomult URL1 URL2` | Downloads multiple videos from space-separated links. |
| `/tiktokpost URL` | Downloads one TikTok video or photo post. Photo slides are bundled into ZIP files. |
| `/tiktokcover URL` | Downloads the cover of a TikTok video. |
| `/instagram MODE USERNAME [SESSION]` | Downloads Instagram content using the default or named session. |
| `/highlightcover USERNAME [SESSION]` | Downloads only the covers of an Instagram profile's highlights. |

### Instagram modes

| Mode | Content |
| --- | --- |
| `allpost` | Available profile posts. |
| `userprofile` | Profile picture and basic profile information in JSON. |
| `highlights` | Available highlight covers and items. |
| `stories` | Currently available stories. |

### Examples

```text
/video https://www.tiktok.com/@creator/video/123456789
/videomult https://example.com/video1 https://example.com/video2
/tiktokpost https://www.tiktok.com/@creator/photo/123456789
/tiktokcover https://www.tiktok.com/@creator/video/123456789
/instagram userprofile example_user
/highlightcover example_user
/instagram stories example_user work
```

Replace the example links and usernames with content you are authorized to download. The last example uses `sessions/work.txt`.

## 📁 Project structure

```text
.
├── bot.py              # Telegram commands and file delivery
├── downloader.py       # yt-dlp and Instaloader downloads
├── config.py           # Environment settings and paths
├── requirements.txt    # Python dependencies
├── cookies.txt         # Default Instagram session (private)
├── sessions/           # Optional named cookie files (private)
└── temp/               # Temporary downloads
```

Instagram images are sent in ZIP archives as Telegram documents. Archives are split to stay within the 50 MB upload limit. Videos and profile JSON files are sent separately. An individual file over the limit is skipped. Large profiles may take time to download, and availability depends on the account's permissions and Instagram's request limits.

The TikTok post and cover commands use `gallery-dl` and accept links to a single post, including TikTok short links. These commands and `/highlightcover` run in private chats. TikTok video covers may be unavailable for some posts. Highlight covers use the same Instagram session configuration as other Instagram downloads.

Network timeouts for yt-dlp, Instaloader, and Telegram uploads are set to 600 seconds. These are network operation timeouts, so a complete download can take longer.

If an Instagram post times out, the bot can continue with later posts and warn that the result may be incomplete. After repeated timeouts or other errors, it sends any media already downloaded and reports the reason when available.

When Instagram reports a request restriction or rate limit, the bot pauses requests for that cookie file for 30 minutes. This local pause lasts until the bot restarts. Instagram may require a longer wait or account review.

## 🔒 Protect your credentials

Keep `.env`, cookie files, and `sessions/` private and out of Git. Session cookies can grant access to the associated account. Use only accounts you control and content you have permission to access.

---

<div align="center">
  <sub>Built with Python, python-telegram-bot, yt-dlp, gallery-dl, and Instaloader.</sub>
</div>
