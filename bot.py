from config import ALLOWED_ID,TOKEN,TEMP_DIR
from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)
from downloader import download

# Function that verifies if USER.ID is the same as ALLOWED one
def autho(update : Update) -> bool:
    user = update.effective_user # extract user id
    if user is None or ALLOWED_ID is None:
        return False
    is_allowed = user.id in ALLOWED_ID
    return False if not is_allowed else True

async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([
        BotCommand("start","Launch App"),
        BotCommand("video","Download a video: /video [URL]"),
        BotCommand("videomult","Download multiple videos separate by space: /videomult [] []")
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    testo = (
    "🎬 *TikTok Downloader Bot*\n\n"
    "Send me a TikTok video link and I'll send the video right here in chat.\n\n"
    "📌 *How it works*\n"
    "• Paste the video URL (short links such as `vm.tiktok.com` or `vt.tiktok.com` work too)\n"
    "• Wait for the download to finish\n"
    "• Get the video ready to watch or forward\n\n"
    "⚠️ *Limits & notes*\n"
    "• Maximum supported size: *50 MB* (Telegram limit)\n"
    "• Some private or protected content may require authentication\n\n"
    "Send me your first link whenever you're ready! 🚀"
    )
    await update.message.reply_text(testo,parse_mode="Markdown")
    path_video = None


async def video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    MAX_SIZE = 50 * 1024 * 1024 # telegram can only send max 50mb videos
    URL = update.message.text.strip().split() if update.message and update.message.text else []
    if URL and len(URL) > 1:
        path_video = None
        try:
            await update.message.reply_text(f"⏳ *Download started*\nDownloading the video from `{URL[1]}`…", parse_mode="Markdown")
            path_video = download(URL[1])
            if path_video.stat().st_size > MAX_SIZE:
                await update.message.reply_text("⚠️ *File too large*\nThe video exceeds the 50 MB limit.", parse_mode="Markdown")
            else:
                with path_video.open("rb") as video_file:
                    await update.message.reply_video(path_video)
                    await update.message.reply_text(f"✅ *Download complete*\nVideo downloaded from `{URL[1]}`.", parse_mode="Markdown") 
        except RuntimeError as err:
            await update.message.reply_text("❌ *Download failed*\nCheck the link and try again.", parse_mode="Markdown")
            return
        finally:
            if path_video:
                path_video.unlink(missing_ok=True) # delete the files from disk
    else:
        await update.message.reply_text("⚠️ *Missing link*\nUse `/video URL` and include the video link.", parse_mode="Markdown")
    
async def videomult(update: Update,context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    texts = update.message.text.strip().split() if update.message and update.message.text else []
    if len(texts[1:]) < 2:
        await update.message.reply_text("⚠️ *Missing links*\nUse `/videomult URL1 URL2` and include at least two links.", parse_mode="Markdown")
        return
    else:
        urls = texts[1:]
    counter = 1
    if urls and len(urls) > 1:
        for url in urls:
            if url:
                path_video = None
                try:
                    path_video = download(url)
                    await update.message.reply_text(f"⏳ *Video {counter}: download started*\n`{url}`", parse_mode="Markdown")
                    MAX_SIZE = 50 * 1024 * 1024
                    if path_video.stat().st_size > MAX_SIZE:
                        await update.message.reply_text(f"⚠️ *Video {counter} is too large*\nThe file exceeds the 50 MB limit.", parse_mode="Markdown")
                    else:
                        with path_video.open("rb") as video_file:
                            await update.message.reply_video(video_file)
                            await update.message.reply_text(f"✅ *Video {counter}: download complete*\n`{url}`", parse_mode="Markdown") 
                except RuntimeError as err:
                    await update.message.reply_text(f"❌ *Video {counter}: download failed*\nCheck the link and try again.", parse_mode="Markdown")
                    continue
                finally:
                    counter += 1
                    if path_video:
                        path_video.unlink(missing_ok=True) # delete the files from disk
    else:
        await update.message.reply_text("⚠️ *Invalid links*\nUse `/videomult URL1 URL2` and include at least two links.", parse_mode="Markdown")



def main() -> None:
    app = (Application
           .builder()
           .token(TOKEN)
            .connect_timeout(240)
            .write_timeout(240)
            .read_timeout(240)
           .post_init(post_init)
           .build()
           )
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("video",video))
    app.add_handler(CommandHandler("videomult",videomult))
    app.run_polling()


if __name__ == "__main__":
    main()