from config import ALLOWED_ID,TOKEN,TEMP_DIR
import asyncio
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import time
from zipfile import ZIP_STORED, ZipFile
from pathlib import Path
from html import escape
from http.cookiejar import MozillaCookieJar, LoadError
from urllib.parse import urlsplit
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, Conflict, RetryAfter, TelegramError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from downloader import (
    cleanup_download, download, download_tiktok_post, inloader, is_instagram_output, preview_media,
)
from media_cleanup import forget_media, known_media, remember_media

logger = logging.getLogger(__name__)
BOT_VERSION = "3.5.0"
BOT_STARTED_AT: float | None = None
ACTIVE_OPERATIONS: dict[str, str] = {}
PROGRESS_STARTED_AT: dict[tuple[int, int], float] = {}


async def set_profile_status(application: Application, online: bool) -> None:
    status = "Online" if online else "Offline"
    short = f"Social Downloader · v{BOT_VERSION} · {status}"
    description = (
        f"🎬 Social Downloader\n"
        f"Version {BOT_VERSION} · {status}\n\n"
        "Download from supported media sites, TikTok and authorized Instagram content. "
        "Use /start to open the menu."
    )
    try:
        await application.bot.set_my_short_description(
            short_description=short, connect_timeout=5, read_timeout=10, write_timeout=10
        )
    except TelegramError:
        logger.warning("Could not update the bot's short description.")
    try:
        await application.bot.set_my_description(
            description=description, connect_timeout=5, read_timeout=10, write_timeout=10
        )
    except TelegramError:
        logger.warning("Could not update the bot's description.")


async def post_stop(application: Application) -> None:
    if not application.bot_data.get("polling_conflict"):
        await set_profile_status(application, False)


def track_media(message) -> None:
    try:
        remember_media(message)
    except sqlite3.Error:
        logger.error("Could not record a media message for cleanup.")


async def track_incoming_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        track_media(update.message)


async def can_clear_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not autho(update) or not update.effective_chat or not update.effective_user:
        return False
    chat = update.effective_chat
    if chat.type == "private":
        return True
    if chat.type not in ("group", "supergroup"):
        return False
    try:
        user = await context.bot.get_chat_member(chat.id, update.effective_user.id)
        bot = await context.bot.get_chat_member(chat.id, context.bot.id)
        return (
            user.status in ("creator", "administrator")
            and bot.status == "administrator"
            and (chat.type == "group" or bool(getattr(bot, "can_delete_messages", False)))
        )
    except TelegramError:
        return False


async def clearmedia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    chat = update.effective_chat
    if message is None or chat is None:
        return
    if not await can_clear_media(update, context):
        await notify(message, "🔒", "Access denied", "In groups, both you and the bot must be administrators.")
        return
    try:
        ids = known_media(chat.id)
    except sqlite3.Error:
        await notify(message, "❌", "Cleanup unavailable", "The media index could not be read.")
        return
    if not ids:
        await notify(message, "ℹ️", "No recorded media", "The bot has no recent media messages to remove in this chat.")
        return
    token = secrets.token_urlsafe(8)
    context.user_data["media_cleanup"] = (chat.id, token, ids, time.monotonic() + 300)
    await message.reply_text(
        f"🧹 Remove {len(ids)} recorded media messages from this chat?\n"
        "This cannot be undone. The confirmation expires in 5 minutes.",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("🗑 Delete media", callback_data=f"media-clean:confirm:{token}"),
            InlineKeyboardButton("Cancel", callback_data=f"media-clean:cancel:{token}"),
        ]]),
    )


async def confirm_clearmedia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat = update.effective_chat
    if not query or not chat:
        return
    pending = context.user_data.get("media_cleanup")
    _, action, token = (query.data or "").split(":", 2)
    if not pending or pending[0] != chat.id or pending[1] != token or pending[3] < time.monotonic():
        await query.answer("Confirmation expired or belongs to another user.", show_alert=True)
        return
    if not await can_clear_media(update, context):
        await query.answer("Access denied.", show_alert=True)
        return
    context.user_data.pop("media_cleanup", None)
    await query.answer()
    if action == "cancel":
        await query.edit_message_text("Cleanup cancelled.")
        return

    await query.edit_message_text("🧹 Removing recorded media…")
    deleted = missing = failed = 0
    ids = pending[2]
    for message_id in ids:
        try:
            await context.bot.delete_message(chat_id=chat.id, message_id=message_id)
        except BadRequest as err:
            if "not found" in str(err).lower():
                missing += 1
            else:
                failed += 1
                continue
        except RetryAfter:
            break
        except TelegramError:
            break
        else:
            deleted += 1
        try:
            forget_media(chat.id, message_id)
        except sqlite3.Error:
            logger.error("Could not update the media cleanup index.")
        await asyncio.sleep(0.06)
    remaining = len(ids) - deleted - missing - failed
    await query.edit_message_text(
        f"🧹 Cleanup finished. Deleted · {deleted}\n"
        f"Already gone · {missing}\nCould not delete · {failed}\nNot processed · {remaining}"
    )



async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    if isinstance(context.error, Conflict):
        logger.error("Another bot instance is polling with this token. Stop the duplicate instance.")
        context.application.bot_data["polling_conflict"] = True
        if context.application.running:
            context.application.stop_running()
        return
    logger.error("Telegram bot error: %s", type(context.error).__name__)


# Function that verifies if USER.ID is the same as ALLOWED one
def autho(update : Update) -> bool:
    user = update.effective_user # extract user id
    if user is None or ALLOWED_ID is None:
        return False
    is_allowed = user.id in ALLOWED_ID
    return False if not is_allowed else True

async def post_init(application: Application) -> None:
    global BOT_STARTED_AT
    BOT_STARTED_AT = time.monotonic()
    await application.bot.set_my_commands([
        BotCommand("start", "Open the main menu"),
        BotCommand("help", "Browse commands and examples"),
        BotCommand("status", "Show bot activity and uptime"),
        BotCommand("video", "Download one TikTok video"),
        BotCommand("download", "Download from a supported website"),
        BotCommand("quality", "Choose download quality"),
        BotCommand("addcookies", "Add another private cookie session"),
        BotCommand("videomult", "Download multiple TikTok videos"),
        BotCommand("cookies", "Import your private cookie file"),
        BotCommand("tiktokpost", "Download a TikTok video or photo post"),
        BotCommand("tiktokcover", "Download a TikTok video cover"),
        BotCommand("instagram", "Download Instagram content"),
        BotCommand("highlightcover", "Download Instagram highlight covers"),
        BotCommand("clearmedia", "Remove recorded media from this chat")
    ])
    await set_profile_status(application, True)

PANELS = {
    "home": (
        f"<b>✨ SOCIAL STUDIO</b>  <code>v{BOT_VERSION}</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Your media, ready in a few taps.</i>\n\n"
        "<b>QUICK START</b>\n"
        "①  Paste a link into the chat\n"
        "②  Check the provider and media preview\n"
        "③  Confirm the download at your chosen quality\n\n"
        "<b>EXPLORE</b>\n"
        "🌐  Universal links · video and audio\n"
        "🎵  TikTok · videos, posts and covers\n"
        "📷  Instagram · posts, stories and highlights\n\n"
        "Choose a tool below or send a link now."
    ),
    "download": (
        "<b>🌐 UNIVERSAL DOWNLOAD</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>Bring a link from a supported site.</b>\n"
        "Paste it here or use <code>/download URL [SESSION]</code>.\n\n"
        "<b>Before it starts, you’ll see:</b>\n"
        "• detected provider and media title\n"
        "• duration and estimated file size\n"
        "• the quality that will be used\n\n"
        "Tap <b>Download</b> to confirm. Maximum quality is the default; playlists are off."
    ),
    "cookies": (
        "<b>🍪 COOKIE SESSIONS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>Default account</b>\n"
        "The cookie paths in <code>.env</code> are used unless you select another session.\n\n"
        "<b>Add another account</b>\n"
        "1. Send <code>/addcookies NAME</code>\n"
        "2. Upload its Netscape-format cookie file as a document\n"
        "3. Select it with <code>/download URL NAME</code> or an Instagram command\n\n"
        "Cookie sessions stay private to your Telegram user. Telegram’s in-app browser does not share website cookies with bots. Never send passwords or one-time codes."
    ),
    "tiktok": (
        "<b>🎵 TIKTOK TOOLKIT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>Quick video</b>\n<code>/video URL</code>\n\n"
        "<b>Batch videos</b>\n<code>/videomult URL1 URL2</code>\n\n"
        "<b>Video or photo post</b>\n<code>/tiktokpost URL</code>\n\n"
        "<b>Cover image</b>\n<code>/tiktokcover URL</code>\n\n"
        "Full and short TikTok links are accepted. Downloads over Telegram’s file limit are skipped."
    ),
    "instagram": (
        "<b>📷 INSTAGRAM TOOLKIT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<code>/instagram MODE USERNAME [SESSION]</code>\n\n"
        "<b>Choose what to save</b>\n"
        "• <code>allpost</code> · profile posts\n"
        "• <code>userprofile</code> · picture and details\n"
        "• <code>highlights</code> · covers and items\n"
        "• <code>stories</code> · active stories\n\n"
        "Private profiles, highlights, and stories may need a session with access. Photos and videos are bundled into ZIP files.\n\n"
        "<b>Highlight covers only</b>\n<code>/highlightcover USERNAME [SESSION]</code>"
    ),
    "cleanup": (
        "<b>🧹 CHAT CLEANUP</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Review the media messages this bot has recorded in this chat, then confirm before deletion.\n\n"
        "Telegram limits deletion to recent messages. In groups, you and the bot need administrator access."
    ),
}


QUALITY_LABELS = {"max": "Maximum", "1080": "1080p", "720": "720p", "480": "480p"}


def settings_text(context: ContextTypes.DEFAULT_TYPE) -> str:
    quality = context.user_data.get("quality", "max")
    return (
        "<b>⚙️ DOWNLOAD PREFERENCES</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"<b>Current quality</b>  ·  {QUALITY_LABELS.get(quality, 'Maximum')}\n\n"
        "<b>MAX</b> chooses the best available source.\n"
        "<b>1080p · 720p · 480p</b> cap the video height and can save space.\n\n"
        "Tap a quality below or use <code>/quality 720</code>. The default is MAX; your choice stays in memory until restart."
    )


def uptime_text() -> str:
    if BOT_STARTED_AT is None:
        return "Starting up"
    seconds = max(0, int(time.monotonic() - BOT_STARTED_AT))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, _ = divmod(seconds, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def live_status_text() -> str:
    if ACTIVE_OPERATIONS:
        active = "\n".join(f"• {label}" for label in ACTIVE_OPERATIONS.values())
    else:
        active = "No downloads running"
    return (
        f"🟢 <b>Bot online · v{BOT_VERSION}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"⏱ Uptime · {uptime_text()}\n"
        f"📥 Active operations · {len(ACTIVE_OPERATIONS)}\n\n"
        f"{active}"
    )


def panel_keyboard(panel: str, selected_quality: str = "max") -> InlineKeyboardMarkup:
    if panel == "home":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🌐  Start with a link", callback_data="menu:download")],
            [
                InlineKeyboardButton("🎵  TikTok", callback_data="menu:tiktok"),
                InlineKeyboardButton("📷  Instagram", callback_data="menu:instagram"),
            ],
            [
                InlineKeyboardButton("⚙️  Quality & settings", callback_data="menu:settings"),
                InlineKeyboardButton("📡  Live status", callback_data="menu:status"),
            ],
            [InlineKeyboardButton("🍪  Accounts", callback_data="menu:cookies"),
             InlineKeyboardButton("🧹  Clean media", callback_data="menu:cleanup")],
        ])
    if panel == "settings":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton(("✓ " if selected_quality == "max" else "") + "MAX", callback_data="quality:max"),
             InlineKeyboardButton(("✓ " if selected_quality == "1080" else "") + "1080p", callback_data="quality:1080")],
            [InlineKeyboardButton(("✓ " if selected_quality == "720" else "") + "720p", callback_data="quality:720"),
             InlineKeyboardButton(("✓ " if selected_quality == "480" else "") + "480p", callback_data="quality:480")],
            [InlineKeyboardButton("🍪 Cookie sessions", callback_data="menu:cookies")],
            [InlineKeyboardButton("‹ Home", callback_data="menu:home")],
        ])
    if panel == "cleanup":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🗑 Review media to remove", callback_data="action:clearmedia")],
            [InlineKeyboardButton("‹ Main menu", callback_data="menu:home")],
        ])
    if panel == "status":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Refresh status", callback_data="menu:status")],
            [InlineKeyboardButton("‹ Main menu", callback_data="menu:home")],
        ])
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("‹ Main menu", callback_data="menu:home"),
    ]])


async def notify(message, icon: str, title: str, detail: str | None = None) -> None:
    text = f"{icon} <b>{escape(title)}</b>"
    if detail:
        text += f"\n{escape(detail)}"
    await message.reply_text(text, parse_mode="HTML")


def progress_text(title: str, detail: str, completed: int, total: int, spinner: str = "⏳",
                  elapsed: int = 0) -> str:
    total = max(total, 1)
    completed = min(max(completed, 0), total)
    percent = round(100 * completed / total)
    filled = round(16 * completed / total)
    bar = "▰" * filled + "▱" * (16 - filled)
    detail_lower = detail.lower()
    active = 3 if completed >= total or any(word in detail_lower for word in ("complete", "finished")) else (
        0 if any(word in detail_lower for word in ("download", "connect", "fetch", "check", "inspect")) else (
        1 if any(word in detail_lower for word in ("pack", "zip", "prepar", "archive")) else 2
        )
    )
    phases = ["FETCH", "PROCESS", "SEND"]
    phase_line = "  ".join(
        f"{'✓' if index < active else spinner if index == active else '○'} {phase}"
        for index, phase in enumerate(phases)
    )
    minutes, seconds = divmod(max(elapsed, 0), 60)
    return (
        f"<b>✨ SOCIAL STUDIO  ·  {escape(title)}</b>\n"
        "<code>┏━━━━━━━━━━━━━━━━━━━━━━━━━━┓</code>\n"
        f"<code>┃ {bar}  {percent:3d}% ┃</code>\n"
        f"<code>┃ {phase_line}</code>\n"
        "<code>┗━━━━━━━━━━━━━━━━━━━━━━━━━━┛</code>\n"
        f"\n{spinner}  <b>{escape(detail)}</b>\n"
        f"<code>ELAPSED  {minutes:02d}:{seconds:02d}</code>"
    )


async def start_progress(message, title: str, detail: str, total: int):
    status_message = await message.reply_text(progress_text(title, detail, 0, total), parse_mode="HTML")
    PROGRESS_STARTED_AT[(status_message.chat_id, status_message.message_id)] = time.monotonic()
    return status_message


async def update_progress(status_message, title: str, detail: str, completed: int, total: int,
                          spinner: str = "⏳") -> None:
    try:
        started = PROGRESS_STARTED_AT.get((status_message.chat_id, status_message.message_id), time.monotonic())
        await status_message.edit_text(
            progress_text(title, detail, completed, total, spinner,
                          int(time.monotonic() - started)), parse_mode="HTML"
        )
    except TelegramError:
        logger.debug("Could not update the Telegram download status message.")
    if completed >= total or spinner in {"✅", "❌", "⚠️", "ℹ️"}:
        PROGRESS_STARTED_AT.pop((status_message.chat_id, status_message.message_id), None)


async def run_with_progress(status_message, title: str, detail: str, completed: int, total: int,
                            operation):
    operation_id = secrets.token_urlsafe(5)
    ACTIVE_OPERATIONS[operation_id] = f"{title} · {detail}"
    try:
        await update_progress(status_message, title, detail, completed, total)
        task = asyncio.ensure_future(operation)
        frames = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
        frame = 0
        while not task.done():
            try:
                return await asyncio.wait_for(asyncio.shield(task), timeout=2)
            except asyncio.TimeoutError:
                await update_progress(
                    status_message, title, detail, completed, total, frames[frame % len(frames)]
                )
                frame += 1
        return await task
    finally:
        ACTIVE_OPERATIONS.pop(operation_id, None)


async def send_video_file(message, path: Path) -> bool:
    try:
        with path.open("rb") as video_file:
            sent = await message.reply_video(
                video=video_file, connect_timeout=60, write_timeout=600, read_timeout=600
            )
            track_media(sent)
        return True
    except TimedOut:
        await notify(message, "⚠️", "Upload timed out", "Check the chat before retrying. Telegram may have received the video.")
    except TelegramError:
        await notify(message, "❌", "Upload failed", "Telegram could not send the video.")
    return False


async def send_document_file(message, path: Path):
    with path.open("rb") as file:
        return await message.reply_document(
            document=file, filename=path.name,
            connect_timeout=60, write_timeout=600, read_timeout=600,
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    await update.effective_message.reply_text(
        PANELS["home"], parse_mode="HTML", reply_markup=panel_keyboard("home")
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    message = update.effective_message
    if message is not None:
        await message.reply_text(
            live_status_text(), parse_mode="HTML", reply_markup=panel_keyboard("status")
        )


async def quality_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    if context.args:
        quality = context.args[0].lower().removesuffix("p")
        if quality not in QUALITY_LABELS:
            await notify(update.effective_message, "⚠️", "Choose a quality", "Use /quality max, /quality 1080, /quality 720, or /quality 480.")
            return
        context.user_data["quality"] = quality
    await update.effective_message.reply_text(
        settings_text(context), parse_mode="HTML",
        reply_markup=panel_keyboard("settings", context.user_data.get("quality", "max"))
    )


async def set_quality(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    if not autho(update):
        await query.answer("Access denied.")
        return
    quality = (query.data or "").removeprefix("quality:")
    if quality not in QUALITY_LABELS:
        await query.answer("Unknown quality.", show_alert=True)
        return
    context.user_data["quality"] = quality
    await query.answer(f"Quality set to {QUALITY_LABELS[quality]}.")
    await query.edit_message_text(
        settings_text(context), parse_mode="HTML",
        reply_markup=panel_keyboard("settings", quality)
    )


async def navigate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not autho(update):
        await query.answer("Access denied.")
        return
    panel = (query.data or "").removeprefix("menu:")
    if panel != "status" and panel not in PANELS and panel != "settings":
        await query.answer()
        return
    await query.answer()
    await query.edit_message_text(
        live_status_text() if panel == "status" else settings_text(context) if panel == "settings" else PANELS[panel],
        parse_mode="HTML",
        reply_markup=panel_keyboard(panel, context.user_data.get("quality", "max"))
    )


async def menu_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    if not autho(update):
        await query.answer("Access denied.")
        return
    await query.answer()
    await clearmedia(update, context)


async def video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    URL = update.message.text.strip().split() if update.message and update.message.text else []
    if URL and len(URL) > 1:
        path_video = None
        status = await start_progress(update.message, "TikTok video", "Preparing download", 2)
        try:
            path_video = await run_with_progress(
                status, "TikTok video", "Downloading video", 0, 2,
                asyncio.to_thread(download, URL[1], None, context.user_data.get("quality", "max")),
            )
            if path_video.stat().st_size > MAX_UPLOAD_SIZE:
                await update_progress(status, "TikTok video", "Video exceeds Telegram's upload limit", 2, 2, "⚠️")
            else:
                sent = await run_with_progress(
                    status, "TikTok video", "Sending video to Telegram", 1, 2,
                    send_video_file(update.message, path_video),
                )
                await update_progress(
                    status, "TikTok video", "Complete" if sent else "Upload failed", 2, 2,
                    "✅" if sent else "❌",
                )
        except (RuntimeError, OSError) as err:
            await update_progress(status, "TikTok video", str(err), 2, 2, "❌")
        finally:
            if path_video:
                cleanup_download(path_video)
    else:
        await notify(update.message, "⚠️", "Missing link", "Use /video URL to download a video.")


def message_urls(message) -> list[str]:
    raw = (message.text or "").split()
    urls = []
    for word in raw:
        try:
            if urlsplit(word).scheme in {"http", "https"}:
                urls.append(word)
        except ValueError:
            continue
    return urls


async def universal_download(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    message = update.effective_message
    if message is None:
        return
    args = context.args
    urls = [args[0]] if args else message_urls(message)
    if not args and not urls:
        return
    session = args[1] if len(args) == 2 else None
    if len(urls) != 1 or len(args) > 2:
        await notify(message, "⚠️", "Send one media link", "Use /download URL [SESSION]. Playlists are disabled.")
        return
    url = urls[0]
    cookie_file = None
    if session:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", session):
            await notify(message, "⚠️", "Invalid session name", "Use only letters, numbers, underscores, and hyphens.")
            return
        from config import INSTAGRAM_SESSIONS_DIR
        user = update.effective_user
        candidate = INSTAGRAM_SESSIONS_DIR / f"telegram-{user.id}-{session}.txt" if user else None
        if candidate is None or not candidate.is_file():
            await notify(message, "⚠️", "Cookie session not found", "Use /addcookies NAME to add a private session first.")
            return
        cookie_file = str(candidate)
    status_message = await start_progress(message, "Link preview", "Inspecting provider", 1)
    try:
        info = await run_with_progress(
            status_message, "Link preview", "Inspecting provider", 0, 1,
            asyncio.to_thread(preview_media, url, cookie_file),
        )
    except (RuntimeError, ValueError, OSError) as err:
        await update_progress(status_message, "Preview unavailable", str(err), 1, 1, "❌")
        return

    title = str(info.get("title") or "Untitled media")[:180]
    provider = str(info.get("provider") or "Supported website")[:80]
    duration = info.get("duration")
    duration_text = "Unknown"
    if isinstance(duration, (int, float)):
        minutes, seconds = divmod(max(0, int(duration)), 60)
        duration_text = f"{minutes}:{seconds:02d}"
    size = info.get("size")
    size_text = f"{size / 1_000_000:.1f} MB" if isinstance(size, (int, float)) else "Not provided"
    quality = context.user_data.get("quality", "max")
    token = secrets.token_urlsafe(7)
    context.user_data["pending_download"] = {
        "token": token,
        "url": url,
        "session": session,
        "quality": quality,
        "expires": time.monotonic() + 300,
    }
    PROGRESS_STARTED_AT.pop((status_message.chat_id, status_message.message_id), None)
    await status_message.edit_text(
        "<b>✨ MEDIA PREVIEW</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🎞  <b>{escape(title)}</b>\n\n"
        "<b>DETAILS</b>\n"
        f"🌐  Source     ·  {escape(provider)}\n"
        f"⏱  Duration ·  {escape(duration_text)}\n"
        f"📦  Estimate ·  {escape(size_text)}\n"
        f"💎  Quality   ·  {escape(QUALITY_LABELS.get(quality, 'Maximum'))}\n\n"
        "Review the details, then choose an action below.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("⬇  Download", callback_data=f"media:download:{token}"),
            InlineKeyboardButton("Cancel", callback_data=f"media:cancel:{token}"),
        ]]),
    )


async def confirm_download(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    message = update.effective_message
    user = update.effective_user
    if not query or not message or not user:
        return
    if not autho(update):
        await query.answer("Access denied.")
        return
    _, action, token = (query.data or "").split(":", 2)
    pending = context.user_data.get("pending_download")
    if not pending or pending.get("token") != token or pending.get("expires", 0) < time.monotonic():
        context.user_data.pop("pending_download", None)
        await query.answer("Preview expired. Send the link again.", show_alert=True)
        await query.edit_message_reply_markup(reply_markup=None)
        return
    context.user_data.pop("pending_download", None)
    await query.answer()
    if action == "cancel":
        await query.edit_message_reply_markup(reply_markup=None)
        await query.edit_message_text("Download cancelled.")
        return

    cookie_file = None
    session = pending.get("session")
    if session:
        from config import INSTAGRAM_SESSIONS_DIR
        candidate = INSTAGRAM_SESSIONS_DIR / f"telegram-{user.id}-{session}.txt"
        if not candidate.is_file():
            await query.edit_message_reply_markup(reply_markup=None)
            await query.edit_message_text("Cookie session not found. Add it again with /addcookies.")
            return
        cookie_file = str(candidate)
    await query.edit_message_reply_markup(reply_markup=None)
    PROGRESS_STARTED_AT[(message.chat_id, message.message_id)] = time.monotonic()
    await deliver_universal(message, pending["url"], cookie_file, pending.get("quality", "max"))


async def deliver_universal(message, url: str, cookie_file: str | None, quality: str) -> None:
    status_message = message
    path_video = None
    await update_progress(status_message, "Universal download", "Downloading at selected quality", 0, 2)
    try:
        path_video = await run_with_progress(
            status_message, "Universal download", "Downloading media", 0, 2,
            asyncio.to_thread(download, url, cookie_file, quality),
        )
        if path_video.stat().st_size > MAX_UPLOAD_SIZE:
            await update_progress(status_message, "Universal download", "File exceeds Telegram's upload limit", 2, 2, "⚠️")
            return
        sent_message = await run_with_progress(
            status_message, "Universal download", "Sending file to Telegram", 1, 2,
            send_document_file(message, path_video),
        )
        track_media(sent_message)
        await update_progress(status_message, "Universal download", "Complete", 2, 2, "✅")
    except (RuntimeError, ValueError, OSError) as err:
        await update_progress(status_message, "Download failed", str(err), 2, 2, "❌")
    except (TimedOut, TelegramError):
        await update_progress(status_message, "Upload failed", "Telegram could not send the file.", 2, 2, "❌")
    finally:
        if path_video:
            cleanup_download(path_video)


async def text_link_download(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message and message_urls(update.effective_message):
        await universal_download(update, context)


async def addcookies(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    message = update.effective_message
    if message is None or update.effective_user is None:
        return
    if len(context.args) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", context.args[0]):
        await notify(message, "⚠️", "Choose a session name", "Use /addcookies NAME, then upload a Netscape cookie file as a document.")
        return
    context.user_data["cookie_session_pending"] = context.args[0]
    await notify(message, "🍪", "Ready for cookie file", "Now upload your own Netscape-format cookie file as a document in this private chat.")


async def cookies_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    await update.effective_message.reply_text(PANELS["cookies"], parse_mode="HTML")


async def receive_cookies(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    message = update.effective_message
    user = update.effective_user
    document = message.document if message else None
    session = context.user_data.get("cookie_session_pending")
    if not message or not user or not document or not session:
        return
    if document.file_size and document.file_size > 5_000_000:
        await notify(message, "⚠️", "Cookie file too large", "Cookie files must be 5 MB or smaller.")
        return
    from config import INSTAGRAM_SESSIONS_DIR
    INSTAGRAM_SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    target = INSTAGRAM_SESSIONS_DIR / f"telegram-{user.id}-{session}.txt"
    temporary = INSTAGRAM_SESSIONS_DIR / f".upload-{secrets.token_hex(8)}.tmp"
    try:
        telegram_file = await document.get_file()
        await telegram_file.download_to_drive(custom_path=str(temporary))
        jar = MozillaCookieJar(str(temporary))
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except (OSError, LoadError):
            raise ValueError("The file is not a readable Netscape cookie file.") from None
        if not any(True for _ in jar):
            raise ValueError("The cookie file is empty.")
        os.chmod(temporary, 0o600)
        temporary.replace(target)
        context.user_data.pop("cookie_session_pending", None)
        await notify(message, "✅", "Cookie session saved", "Select it by name for universal or Instagram downloads.")
    except (TelegramError, OSError, ValueError) as err:
        temporary.unlink(missing_ok=True)
        await notify(message, "❌", "Cookie import failed", str(err))
    
async def videomult(update: Update,context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    texts = update.message.text.strip().split() if update.message and update.message.text else []
    if len(texts[1:]) < 2:
        await notify(update.message, "⚠️", "Missing links", "Use /videomult URL1 URL2 with at least two links.")
        return
    else:
        urls = texts[1:]
    if urls and len(urls) > 1:
        total = len(urls) * 2
        completed = failed = skipped = sent_count = 0
        status = await start_progress(update.message, "TikTok batch", "Starting downloads", total)
        for index, url in enumerate(urls, start=1):
            path_video = None
            try:
                path_video = await run_with_progress(
                    status, "TikTok batch", f"Downloading video {index}/{len(urls)}", completed, total,
                    asyncio.to_thread(download, url, None, context.user_data.get("quality", "max")),
                )
                completed += 1
                if path_video.stat().st_size > MAX_UPLOAD_SIZE:
                    skipped += 1
                    completed += 1
                    await update_progress(
                        status, "TikTok batch", f"Video {index}/{len(urls)} exceeds the upload limit",
                        completed, total, "⚠️",
                    )
                    continue
                did_send = await run_with_progress(
                    status, "TikTok batch", f"Sending video {index}/{len(urls)}", completed, total,
                    send_video_file(update.message, path_video),
                )
                completed += 1
                sent_count += int(did_send)
                failed += int(not did_send)
            except (RuntimeError, OSError):
                failed += 1
                completed = min(total, completed + 2)
                await update_progress(
                    status, "TikTok batch", f"Video {index}/{len(urls)} failed; continuing",
                    completed, total, "⚠️",
                )
            finally:
                if path_video:
                    cleanup_download(path_video)
        await update_progress(
            status, "TikTok batch complete",
            f"Sent · {sent_count} · Failed · {failed} · Over limit · {skipped}", total, total,
            "✅" if not failed and not skipped else "⚠️",
        )
    else:
        await notify(update.message, "⚠️", "Invalid links", "Use /videomult URL1 URL2 with at least two links.")



MAX_UPLOAD_SIZE = 49_000_000
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}


def archive_images(files: list[Path], folder: Path) -> list[Path]:
    images = [path for path in files if path.suffix.lower() in IMAGE_EXTENSIONS]
    other_files = [path for path in files if path.suffix.lower() not in IMAGE_EXTENSIONS]
    outputs = []
    batch = []
    estimated_size = 22
    archive_number = 1

    def save_batch() -> None:
        nonlocal archive_number
        archive = folder / f"images-{archive_number:03d}.zip"
        with ZipFile(archive, "w", compression=ZIP_STORED) as zip_file:
            for image in batch:
                zip_file.write(image, arcname=str(image.relative_to(folder)))
        if archive.stat().st_size <= MAX_UPLOAD_SIZE:
            outputs.append(archive)
        else:
            archive.unlink()
            outputs.extend(batch)
        archive_number += 1

    for image in images:
        # ZIP headers and the UTF-8 filename add space to each entry.
        entry_size = image.stat().st_size + 128 + 2 * len(str(image.relative_to(folder)).encode("utf-8"))
        if batch and estimated_size + entry_size > MAX_UPLOAD_SIZE:
            save_batch()
            batch = []
            estimated_size = 22
        if estimated_size + entry_size > MAX_UPLOAD_SIZE:
            outputs.append(image)
        else:
            batch.append(image)
            estimated_size += entry_size
    if batch:
        save_batch()
    return outputs + other_files


def archive_instagram_media(files: list[Path], folder: Path) -> list[Path]:
    media_extensions = IMAGE_EXTENSIONS | {".mp4", ".webm"}
    media_files = [path for path in files if path.suffix.lower() in media_extensions]
    other_files = [path for path in files if path.suffix.lower() not in media_extensions]
    outputs: list[Path] = []
    batch: list[Path] = []
    estimated_size = 22
    archive_number = 1
    archive_target = MAX_UPLOAD_SIZE - 64 * 1024

    def save_batch(items: list[Path]) -> None:
        nonlocal archive_number
        archive = folder / f"instagram-{archive_number:03d}.zip"
        archive_number += 1
        with ZipFile(archive, "w", compression=ZIP_STORED) as zip_file:
            for path in items:
                zip_file.write(path, arcname=str(path.relative_to(folder)))
        if archive.stat().st_size <= MAX_UPLOAD_SIZE:
            outputs.append(archive)
        else:
            archive.unlink()
            if len(items) == 1:
                outputs.extend(items)
            else:
                midpoint = len(items) // 2
                save_batch(items[:midpoint])
                save_batch(items[midpoint:])

    for path in media_files:
        entry_size = path.stat().st_size + 128 + 2 * len(str(path.relative_to(folder)).encode("utf-8"))
        if batch and estimated_size + entry_size > archive_target:
            save_batch(batch)
            batch = []
            estimated_size = 22
        if entry_size + 22 > archive_target:
            if batch:
                save_batch(batch)
                batch = []
                estimated_size = 22
            outputs.append(path)
        else:
            batch.append(path)
            estimated_size += entry_size
    if batch:
        save_batch(batch)
    return outputs + other_files


async def instagram(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    message = update.effective_message
    if message is None:
        return
    args = context.args
    if len(args) not in (2, 3) or args[0] not in {"allpost", "userprofile", "highlights", "stories"}:
        await notify(message, "⚠️", "Invalid command", "Use /instagram MODE USERNAME [SESSION]. Open /help for the available modes.")
        return
    mode, username = args[:2]
    session = args[2] if len(args) == 3 else None
    await deliver_instagram(message, mode, username, session, update.effective_user.id)


async def highlightcover(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    message = update.effective_message
    if message is None:
        return
    if len(context.args) not in (1, 2):
        await notify(message, "⚠️", "Missing username", "Use /highlightcover USERNAME [SESSION].")
        return
    await deliver_instagram(
        message, "highlightcovers", context.args[0],
        context.args[1] if len(context.args) == 2 else None,
        update.effective_user.id,
    )


async def deliver_instagram(message, mode: str, username: str, session: str | None,
                            session_owner: int | None = None) -> None:
    title = f"Instagram · {mode} · @{username}"
    status_message = await start_progress(message, title, "Connecting to Instagram", 3)
    try:
        with tempfile.TemporaryDirectory(prefix="instagram-", dir=TEMP_DIR) as temp:
            warnings = []
            folder = await run_with_progress(
                status_message, title, "Downloading media", 0, 3,
                asyncio.to_thread(inloader, username, mode, Path(temp), session, warnings, session_owner),
            )
            await update_progress(status_message, title, "Download finished; preparing files", 1, 3)
            for warning in warnings:
                await notify(message, "⚠️", "Download warning", warning)
            files = sorted(path for path in folder.rglob("*") if is_instagram_output(path))
            if not files:
                await update_progress(status_message, title, "No content found", 3, 3, "ℹ️")
                return
            files = await run_with_progress(
                status_message, title, "Creating ZIP archives", 1, 3,
                asyncio.to_thread(archive_instagram_media, files, folder),
            )
            total = 2 + len(files)
            await update_progress(status_message, title, f"Sending {len(files)} files", 2, total)
            sent = failed = skipped = 0
            for index, path in enumerate(files, start=1):
                if path.stat().st_size > MAX_UPLOAD_SIZE:
                    skipped += 1
                    await update_progress(
                        status_message, title, f"Skipping oversized file {index}/{len(files)}", 2 + index, total, "⚠️"
                    )
                    continue
                try:
                    sent_message = await run_with_progress(
                        status_message, title, f"Uploading archive {index}/{len(files)} · {path.name}",
                        1 + index, total,
                        send_document_file(message, path),
                    )
                    track_media(sent_message)
                    sent += 1
                except (TimedOut, TelegramError, OSError):
                    failed += 1
                await update_progress(
                    status_message, title, f"Processed file {index}/{len(files)}", 2 + index, total,
                    "⚠️" if failed or skipped else "⏳",
                )
            if failed and not sent:
                status = "Telegram upload failed"
                icon = "❌"
            elif failed or skipped or warnings:
                status = "Instagram download partial"
                icon = "⚠️"
            else:
                status = "Instagram download complete"
                icon = "✅"
            await update_progress(
                status_message, status,
                f"Files sent · {sent} · Upload failures · {failed} · Over size limit · {skipped}",
                total, total, icon,
            )
    except (ValueError, RuntimeError, OSError) as err:
        await update_progress(status_message, "Instagram download failed", str(err), 3, 3, "❌")
    except TimedOut:
        await update_progress(
            status_message, "Upload timed out",
            "Telegram may have received a file. Check the chat before retrying.", 3, 3, "⚠️",
        )
    except TelegramError:
        await update_progress(status_message, "Upload failed", "Telegram could not send the downloaded files.", 3, 3, "❌")


async def tiktok_media(update: Update, context: ContextTypes.DEFAULT_TYPE, cover_only: bool) -> None:
    if not autho(update) or not update.effective_chat or update.effective_chat.type != "private":
        return
    message = update.effective_message
    if message is None:
        return
    command = "/tiktokcover" if cover_only else "/tiktokpost"
    if len(context.args) != 1:
        await notify(message, "⚠️", "Missing link", f"Use {command} URL.")
        return
    title = "TikTok cover" if cover_only else "TikTok post"
    status_message = await start_progress(message, title, "Connecting to TikTok", 3)
    try:
        with tempfile.TemporaryDirectory(prefix="tiktok-", dir=TEMP_DIR) as temp:
            folder = Path(temp)
            files = await run_with_progress(
                status_message, title, "Downloading post media", 0, 3,
                asyncio.to_thread(download_tiktok_post, context.args[0], folder, cover_only),
            )
            if not cover_only:
                files = await run_with_progress(
                    status_message, title, "Packing photo slides", 1, 3,
                    asyncio.to_thread(archive_images, files, folder),
                )
            else:
                await update_progress(status_message, title, "Cover ready", 1, 3)
            total = 2 + len(files)
            sent = failed = skipped = 0
            for index, path in enumerate(files, start=1):
                if path.stat().st_size > MAX_UPLOAD_SIZE:
                    skipped += 1
                    await update_progress(
                        status_message, title, f"Skipping oversized file {index}/{len(files)}", 2 + index, total, "⚠️"
                    )
                    continue
                try:
                    sent_message = await run_with_progress(
                        status_message, title, f"Uploading file {index}/{len(files)} · {path.name}",
                        1 + index, total, send_document_file(message, path),
                    )
                    track_media(sent_message)
                    sent += 1
                except (TimedOut, TelegramError, OSError):
                    failed += 1
                await update_progress(
                    status_message, title, f"Processed file {index}/{len(files)}", 2 + index, total,
                    "⚠️" if failed or skipped else "⏳",
                )
            if failed and not sent:
                final_title, icon = "Telegram upload failed", "❌"
            elif failed or skipped:
                final_title, icon = "TikTok download partial", "⚠️"
            else:
                final_title, icon = "TikTok download complete", "✅"
            await update_progress(
                status_message, final_title,
                f"Files sent · {sent} · Upload failures · {failed} · Over size limit · {skipped}",
                total, total, icon,
            )
    except (ValueError, RuntimeError, OSError) as err:
        await update_progress(status_message, "TikTok download failed", str(err), 3, 3, "❌")
    except TimedOut:
        await update_progress(
            status_message, "Upload timed out",
            "Telegram may have received a file. Check the chat before retrying.", 3, 3, "⚠️",
        )
    except TelegramError:
        await update_progress(status_message, "Upload failed", "Telegram could not send the downloaded files.", 3, 3, "❌")


async def tiktokpost(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await tiktok_media(update, context, False)


async def tiktokcover(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await tiktok_media(update, context, True)


def main() -> None:
    app = (Application
           .builder()
           .token(TOKEN)
            .connect_timeout(600)
            .write_timeout(600)
            .read_timeout(600)
            .media_write_timeout(600)
           .post_init(post_init)
           .post_stop(post_stop)
           .build()
           )
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("help",start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("quality", quality_command))
    app.add_handler(CallbackQueryHandler(navigate, pattern=r"^menu:(home|tiktok|instagram|download|cookies|cleanup|status|settings)$"))
    app.add_handler(CallbackQueryHandler(set_quality, pattern=r"^quality:(max|1080|720|480)$"))
    app.add_handler(CallbackQueryHandler(confirm_download, pattern=r"^media:(download|cancel):[A-Za-z0-9_-]+$"))
    app.add_handler(CallbackQueryHandler(menu_action, pattern=r"^action:clearmedia$"))
    app.add_handler(CallbackQueryHandler(
        confirm_clearmedia, pattern=r"^media-clean:(confirm|cancel):[A-Za-z0-9_-]+$"
    ))
    app.add_handler(CommandHandler("video",video))
    app.add_handler(CommandHandler("download", universal_download))
    app.add_handler(CommandHandler("addcookies", addcookies))
    app.add_handler(CommandHandler("cookies", cookies_help))
    app.add_handler(MessageHandler(filters.Document.ALL, receive_cookies), group=0)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_link_download), group=2)
    app.add_handler(CommandHandler("videomult",videomult))
    app.add_handler(CommandHandler("tiktokpost",tiktokpost))
    app.add_handler(CommandHandler("tiktokcover",tiktokcover))
    app.add_handler(CommandHandler("instagram",instagram))
    app.add_handler(CommandHandler("highlightcover",highlightcover))
    app.add_handler(CommandHandler("clearmedia", clearmedia))
    media_filter = (
        filters.PHOTO | filters.VIDEO | filters.ANIMATION | filters.Document.ALL
        | filters.AUDIO | filters.VOICE | filters.VIDEO_NOTE | filters.Sticker.ALL
    )
    app.add_handler(MessageHandler(media_filter, track_incoming_media), group=1)
    app.add_error_handler(handle_error)
    app.run_polling()


if __name__ == "__main__":
    main()
