# Changelog

## 3.0.0

- Added universal single-item downloads through yt-dlp, including automatic downloads when a supported media URL is pasted into chat.
- Added per-user named cookie imports with `/addcookies`; uploaded Netscape cookie files can be selected for universal or Instagram downloads.
- Universal yt-dlp downloads try the configured `COOKIES` file first, then every cookie session added by the requesting user, and stop at the first successful download.
- Instagram cookie handling no longer rejects a session solely because Instagram's preliminary login probe is unavailable; the requested operation now verifies access.
- Restored three connection attempts for Instagram requests and included the underlying connection detail in failure messages.
- Instagram commands without an explicit session now try the configured default and each session added by the requesting Telegram user. Transient Stories connection errors retry with backoff; login redirects move on to the next session.
- Kept the `.env` cookie files as the default sessions and added dedicated menu panels for universal links and cookie help.
- Added URL scheme and local host checks for universal downloads and isolated output filenames for concurrent requests.
- Updated bot descriptions and documentation for the v3.0 commands and cookie workflow.

## 2.0.0

- Added a live bot status panel with version, uptime, and active download stages.
- Updated the main menu and command list for faster access to TikTok, Instagram, status, and media cleanup.
- Added animated progress cards that follow each download, archive, and upload phase.
- Split Instagram photos and videos into numbered ZIP archives under Telegram's upload size limit.
- Continued sending later archives when one upload fails and summarized the result.
- Backported Instaloader's current stories and highlights queries for the 4.16.x series.
