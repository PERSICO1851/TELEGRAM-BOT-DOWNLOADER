from config import ALLOWED_ID,TOKEN,TEMP_DIR
import asyncio
import logging
import secrets
import sqlite3
import tempfile
import time
from zipfile import ZIP_STORED, ZipFile
from pathlib import Path
from html import escape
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
    download, download_tiktok_post, inloader, is_instagram_output,
)
from media_cleanup import forget_media, known_media, remember_media

logger = logging.getLogger(__name__)
BOT_VERSION = "1.1.0"


async def set_profile_status(application: Application, online: bool) -> None:
    status = "Online" if online else "Offline"
    short = f"Social Downloader · v{BOT_VERSION} · {status}"
    description = (
        f"🎬 Social Downloader\n"
        f"Version {BOT_VERSION} · {status}\n\n"
        "Download TikTok videos, photo posts and covers, plus Instagram posts, "
        "stories and highlight covers. Use /start to open the menu."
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
    await application.bot.set_my_commands([
        BotCommand("start", "Open the main menu"),
        BotCommand("help", "Browse commands and examples"),
        BotCommand("video", "Download one TikTok video"),
        BotCommand("videomult", "Download multiple TikTok videos"),
        BotCommand("tiktokpost", "Download a TikTok video or photo post"),
        BotCommand("tiktokcover", "Download a TikTok video cover"),
        BotCommand("instagram", "Download Instagram content"),
        BotCommand("highlightcover", "Download Instagram highlight covers"),
        BotCommand("clearmedia", "Remove recorded media from this chat")
    ])
    await set_profile_status(application, True)

PANELS = {
    "home": (
        "🎬 <b>Social Downloader</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Your media workspace, right in Telegram.\n\n"
        "🎵 <b>TikTok</b> · Videos, photo posts and covers\n"
        "📷 <b>Instagram</b> · Posts, profiles, highlights and covers\n\n"
        "Choose a section below to see how to get started.\n\n"
        "🧹 <code>/clearmedia</code> · Remove recorded media from this chat."
    ),
    "tiktok": (
        "🎵 <b>TikTok downloads</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>One video</b>\n<code>/video URL</code>\n\n"
        "<b>Multiple videos</b>\n<code>/videomult URL1 URL2</code>\n\n"
        "<b>Video or photo post</b>\n<code>/tiktokpost URL</code>\n\n"
        "<b>Video cover</b>\n<code>/tiktokcover URL</code>\n\n"
        "Paste full or short TikTok links. Files over 50 MB cannot be sent."
    ),
    "instagram": (
        "📷 <b>Instagram downloads</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<code>/instagram MODE USERNAME [SESSION]</code>\n\n"
        "<b>Modes</b>\n"
        "• <code>allpost</code> · Profile posts\n"
        "• <code>userprofile</code> · Picture and profile details\n"
        "• <code>highlights</code> · Highlight collections\n"
        "• <code>stories</code> · Active stories\n\n"
        "<b>Highlight covers only</b>\n<code>/highlightcover USERNAME [SESSION]</code>\n\n"
        "Images are bundled into ZIP files. Optional sessions use a configured cookie file."
    ),
    "cleanup": (
        "🧹 <b>Media cleanup</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Remove media messages this bot has recorded in the current chat.\n\n"
        "You will see the number of messages first and must confirm before anything is deleted.\n"
        "In groups, you and the bot need administrator access. Telegram limits deletion to recent messages."
    ),
}


def panel_keyboard(panel: str) -> InlineKeyboardMarkup:
    if panel == "home":
        return InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🎵 TikTok", callback_data="menu:tiktok"),
                InlineKeyboardButton("📷 Instagram", callback_data="menu:instagram"),
            ],
            [InlineKeyboardButton("🧹 Clean media", callback_data="menu:cleanup")],
        ])
    if panel == "cleanup":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🗑 Review media to remove", callback_data="action:clearmedia")],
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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    await update.effective_message.reply_text(
        PANELS["home"], parse_mode="HTML", reply_markup=panel_keyboard("home")
    )


async def navigate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not autho(update):
        await query.answer("Access denied.")
        return
    panel = (query.data or "").removeprefix("menu:")
    if panel not in PANELS:
        await query.answer()
        return
    await query.answer()
    await query.edit_message_text(
        PANELS[panel], parse_mode="HTML", reply_markup=panel_keyboard(panel)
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
    MAX_SIZE = 50 * 1024 * 1024 # telegram can only send max 50mb videos
    URL = update.message.text.strip().split() if update.message and update.message.text else []
    if URL and len(URL) > 1:
        path_video = None
        try:
            await notify(update.message, "⏳", "Download started", URL[1])
            path_video = await asyncio.to_thread(download, URL[1])
            if path_video.stat().st_size > MAX_SIZE:
                await notify(update.message, "⚠️", "File too large", "The video exceeds the 50 MB limit.")
            elif await send_video_file(update.message, path_video):
                await notify(update.message, "✅", "Download complete", URL[1])
        except RuntimeError as err:
            await notify(update.message, "❌", "Download failed", "Check the link and try again.")
            return
        finally:
            if path_video:
                path_video.unlink(missing_ok=True) # delete the files from disk
    else:
        await notify(update.message, "⚠️", "Missing link", "Use /video URL to download a video.")
    
async def videomult(update: Update,context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    texts = update.message.text.strip().split() if update.message and update.message.text else []
    if len(texts[1:]) < 2:
        await notify(update.message, "⚠️", "Missing links", "Use /videomult URL1 URL2 with at least two links.")
        return
    else:
        urls = texts[1:]
    counter = 1
    if urls and len(urls) > 1:
        for url in urls:
            if url:
                path_video = None
                try:
                    await notify(update.message, "⏳", f"Video {counter} · Download started", url)
                    path_video = await asyncio.to_thread(download, url)
                    MAX_SIZE = 50 * 1024 * 1024
                    if path_video.stat().st_size > MAX_SIZE:
                        await notify(update.message, "⚠️", f"Video {counter} · File too large", "The file exceeds the 50 MB limit.")
                    elif await send_video_file(update.message, path_video):
                        await notify(update.message, "✅", f"Video {counter} · Download complete", url)
                except RuntimeError as err:
                    await notify(update.message, "❌", f"Video {counter} · Download failed", "Check the link and try again.")
                    continue
                finally:
                    counter += 1
                    if path_video:
                        path_video.unlink(missing_ok=True) # delete the files from disk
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
    await deliver_instagram(message, mode, username, session)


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
    )


async def deliver_instagram(message, mode: str, username: str, session: str | None) -> None:
    await notify(message, "⏳", "Instagram download started", f"{mode} · @{username}")
    try:
        with tempfile.TemporaryDirectory(prefix="instagram-", dir=TEMP_DIR) as temp:
            warnings = []
            folder = await asyncio.to_thread(inloader, username, mode, Path(temp), session, warnings)
            for warning in warnings:
                await notify(message, "⚠️", "Download warning", warning)
            files = sorted(path for path in folder.rglob("*") if is_instagram_output(path))
            if not files:
                await notify(message, "ℹ️", "No content found", "There are no available files to send.")
                return
            files = await asyncio.to_thread(archive_instagram_media, files, folder)
            sent = failed = skipped = 0
            for path in files:
                if path.stat().st_size > MAX_UPLOAD_SIZE:
                    skipped += 1
                    continue
                try:
                    with path.open("rb") as file:
                        sent_message = await message.reply_document(
                            document=file, filename=path.name,
                            connect_timeout=60, write_timeout=600, read_timeout=600,
                        )
                    track_media(sent_message)
                    sent += 1
                except (TimedOut, TelegramError, OSError):
                    failed += 1
            if failed and not sent:
                status = "Telegram upload failed"
                icon = "❌"
            elif failed or skipped or warnings:
                status = "Instagram download partial"
                icon = "⚠️"
            else:
                status = "Instagram download complete"
                icon = "✅"
            await notify(
                message, icon, status,
                f"Files sent · {sent}\nUpload failures · {failed}\nOver size limit · {skipped}",
            )
    except (ValueError, RuntimeError, OSError) as err:
        await notify(message, "❌", "Instagram download failed", str(err))
    except TimedOut:
        await notify(message, "⚠️", "Upload timed out", "Check the chat before retrying. Telegram may have received the file.")
    except TelegramError:
        await notify(message, "❌", "Upload failed", "Telegram could not send the downloaded files.")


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
    await notify(message, "⏳", "TikTok cover started" if cover_only else "TikTok post started")
    try:
        with tempfile.TemporaryDirectory(prefix="tiktok-", dir=TEMP_DIR) as temp:
            folder = Path(temp)
            files = await asyncio.to_thread(download_tiktok_post, context.args[0], folder, cover_only)
            if not cover_only:
                files = await asyncio.to_thread(archive_images, files, folder)
            sent = 0
            for path in files:
                if path.stat().st_size > MAX_UPLOAD_SIZE:
                    await notify(message, "⚠️", "File skipped", "The file exceeded the 50 MB limit.")
                    continue
                with path.open("rb") as file:
                    sent_message = await message.reply_document(
                        document=file, filename=path.name,
                        connect_timeout=60, write_timeout=600, read_timeout=600,
                    )
                    track_media(sent_message)
                sent += 1
            await notify(message, "✅", "TikTok download complete", f"Files sent · {sent}")
    except (ValueError, RuntimeError, OSError) as err:
        await notify(message, "❌", "TikTok download failed", str(err))
    except TimedOut:
        await notify(message, "⚠️", "Upload timed out", "Check the chat before retrying. Telegram may have received the file.")
    except TelegramError:
        await notify(message, "❌", "Upload failed", "Telegram could not send the downloaded files.")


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
    app.add_handler(CallbackQueryHandler(navigate, pattern=r"^menu:(home|tiktok|instagram|cleanup)$"))
    app.add_handler(CallbackQueryHandler(menu_action, pattern=r"^action:clearmedia$"))
    app.add_handler(CallbackQueryHandler(
        confirm_clearmedia, pattern=r"^media-clean:(confirm|cancel):[A-Za-z0-9_-]+$"
    ))
    app.add_handler(CommandHandler("video",video))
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
