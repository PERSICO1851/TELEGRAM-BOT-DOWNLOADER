# Changelog

## 3.5.0

- Added universal single-item downloads through yt-dlp, including automatic downloads when a supported media URL is pasted into chat.
- Added per-user named cookie imports with `/addcookies`; uploaded Netscape cookie files can be selected for universal or Instagram downloads.
- Added optional named cookie selection to universal downloads while keeping the `.env` session as the default.
- Kept Instagram session validation explicit and removed automatic sequential cookie retries.
- Improved animated download cards with percentage, elapsed time, and fetch, process, and send phases.
- Added link previews with provider, title, duration, and approximate size before download confirmation.
- Added maximum, 1080p, 720p, and 480p quality preferences, with maximum as the default.
- Redesigned the Telegram home screen and added a compact preferences panel.
- Added automated checks for link previews, quality selection, progress rendering, URL validation, and temporary-file cleanup.
- Kept the `.env` cookie files as the default sessions and added dedicated menu panels for universal links and cookie help.
- Added URL scheme and local host checks for universal downloads and isolated output filenames for concurrent requests.
- Updated bot descriptions and documentation for the v3.5 commands and cookie workflow.

## 2.0.0

- Added a live bot status panel with version, uptime, and active download stages.
- Updated the main menu and command list for faster access to TikTok, Instagram, status, and media cleanup.
- Added animated progress cards that follow each download, archive, and upload phase.
- Split Instagram photos and videos into numbered ZIP archives under Telegram's upload size limit.
- Continued sending later archives when one upload fails and summarized the result.
- Backported Instaloader's current stories and highlights queries for the 4.16.x series.
