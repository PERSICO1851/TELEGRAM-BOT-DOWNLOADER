<div align="center">

# 🎬 Social Downloader Bot · v3.5

**Download media from supported websites, TikTok and authorized Instagram content from Telegram.**

See the [3.5.0 changelog](CHANGELOG.md) for this release's updates.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white)
![yt-dlp](https://img.shields.io/badge/yt--dlp-Downloads-222222)
![gallery-dl](https://img.shields.io/badge/gallery--dl-Photo%20posts-6D5DFB)
![Instaloader](https://img.shields.io/badge/Instaloader-Instagram-E1306C)

</div>

---

## ✨ Features

- **TikTok videos** — Download one video or submit multiple links.
- **Universal links** — Paste a supported link for a provider, title, duration, and size preview before confirming the download. `/download URL [SESSION]` works too; playlists are disabled.
- **TikTok posts and covers** — Save a video or photo post, or the cover of a video.
- **Instagram content** — Download posts, profile pictures and information, highlights, or active stories available to the configured account.
- **Highlight covers** — Download only the cover images from available Instagram highlights.
- **Session selection** — Use the default environment cookie file or select a named private session.
- **Private cookie sessions** — Add named Netscape cookie files in Telegram private chat for Instagram or universal downloads. The `.env` cookie paths remain the defaults.
- **Quality preferences** — `/quality max`, `/quality 1080`, `/quality 720`, or `/quality 480` sets the cap for yt-dlp downloads. Maximum is the default.
- **Private access** — Only configured Telegram IDs can use the bot. Instagram downloads are available in private chats only.
- **Interactive menu** — Browse TikTok and Instagram guides with inline buttons using `/start` or `/help`.
- **Live status cards** — Animated progress cards show percentage, elapsed time, and fetch, process, and send phases.
- **Activity dashboard** — `/status` shows whether the bot is online, its uptime, and active operations.
- **Instagram archives** — Photos and videos are bundled into numbered ZIP files under Telegram's upload limit.
- **Temporary storage** — Files are removed after the request finishes. Files over 50 MB are skipped.
- **Media cleanup** — Remove recorded media messages with a confirmation button.
- **Stories and highlights compatibility** — Instaloader 4.16.x uses Instagram's current web queries for these modes.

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

Each file represents one Instagram account. For additional accounts, place separate files in `sessions/`, for example `sessions/work.txt`, or add them privately in Telegram with `/addcookies work` and upload the Netscape-format cookie file. Select one by its name when using the command.

The bot checks the session with Instagram before downloading. Expired sessions must be replaced with a valid cookie file. Telegram login does not create an Instagram session.

### 4. Start the bot

```bash
python bot.py
```

Open the bot in Telegram and send `/start` or `/help` to open the interactive menu. Use the buttons to browse each platform's guide or open media cleanup.

### Bot profile status

The bot updates its Telegram profile description and short description with its version and an Online label at startup. On a regular shutdown it attempts to change the label to Offline. Update `BOT_VERSION` in `bot.py` when releasing a new version.

Telegram does not provide a live presence indicator for bots. An unexpected crash or network failure can leave the last description visible until the bot starts again.

## 💬 Commands

| Command | What it does |
| --- | --- |
| `/start` | Shows the welcome message. |
| `/help` | Opens the interactive command guide. |
| `/status` | Shows uptime and current download activity. |
| `/download URL [SESSION]` | Shows a preview, then downloads a single media item from a site supported by yt-dlp after confirmation. Pasting a link does the same. |
| `/quality [max\|1080\|720\|480]` | Shows or changes the quality preference for yt-dlp downloads. The setting is kept in memory until restart. |
| `/addcookies NAME` | Starts a private import of a named Netscape cookie file. Upload the file as a document after the command. |
| `/video URL` | Downloads and sends one video (legacy command). |
| `/videomult URL1 URL2` | Downloads multiple videos from space-separated links. |
| `/tiktokpost URL` | Downloads one TikTok video or photo post. Photo slides are bundled into ZIP files. |
| `/tiktokcover URL` | Downloads the cover of a TikTok video. |
| `/instagram MODE USERNAME [SESSION]` | Downloads Instagram content using the default or named session. |
| `/highlightcover USERNAME [SESSION]` | Downloads highlight covers using the default or named session. |
| `/clearmedia` | Asks for confirmation, then removes recorded media from the current chat. |

### Media cleanup

`/clearmedia` removes media messages recorded while the bot is running, including files it sends and media it receives. Text messages are left alone. The bot stores only chat IDs, message IDs and dates in `temp/media-index.sqlite3`.

Telegram generally allows deletion only within 48 hours. Bots cannot fetch the full chat history, so earlier unrecorded messages cannot be included. In groups, the bot must be an administrator with permission to delete messages, and the requester must be an allowed administrator. Group privacy settings can also limit which incoming media the bot sees.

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

Replace the example links and usernames with content you are authorized to download. The last example uses `sessions/work.txt`. For an uploaded Telegram session, use its name with Instagram or a universal link, such as `/instagram stories example_user work` or `/download URL work`.

Telegram's in-app browser does not expose website login cookies to bots. Cookie sessions must be exported by the account owner in Netscape format and uploaded as a document in the bot's private chat. The bot never asks for account passwords or one-time codes. `/addcookies NAME` stores the additional session privately for that Telegram user; it does not replace `COOKIES` or `INSTAGRAM_COOKIES`.

## 📁 Project structure

```text
.
├── bot.py              # Telegram commands and file delivery
├── downloader.py       # yt-dlp and Instaloader downloads
├── media_cleanup.py    # Media message index for cleanup
├── config.py           # Environment settings and paths
├── requirements.txt    # Python dependencies
├── cookies.txt         # Default Instagram session (private)
├── sessions/           # Optional named cookie files (private)
└── temp/               # Temporary downloads
```

Instagram photos and videos are sent in numbered ZIP archives as Telegram documents. Large profiles are split across archives kept below Telegram's upload limit. Profile JSON files are sent separately. A single media file that cannot fit in one upload is skipped. Upload failures are reported without stopping later archives from being sent.

The TikTok post and cover commands use `gallery-dl` and accept links to a single post, including TikTok short links. These commands and `/highlightcover` run in private chats. TikTok video covers may be unavailable for some posts. Highlight covers use the same Instagram session configuration as other Instagram downloads.

Network timeouts for yt-dlp, Instaloader, and Telegram uploads are set to 600 seconds. These are network operation timeouts, so a complete download can take longer.

If an Instagram post times out, the bot can continue with later posts and warn that the result may be incomplete. After repeated timeouts or other errors, it sends any media already downloaded and reports the reason when available.

For Instaloader 4.16.x, the bot backports the current stories and highlights GraphQL queries from [upstream PR #2801](https://github.com/instaloader/instaloader/pull/2801). The compatibility patch is skipped on Instaloader 4.17 and later.

## 🔒 Protect your credentials

Keep `.env`, cookie files, and `sessions/` private and out of Git. Session cookies can grant access to the associated account. Use only accounts you control and content you have permission to access.

---

<div align="center">
  <sub>Built with Python, python-telegram-bot, yt-dlp, gallery-dl, and Instaloader.</sub>
</div>
