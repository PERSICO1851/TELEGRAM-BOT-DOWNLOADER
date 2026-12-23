from config import ALLOWED_ID,TOKEN,TEMP_DIR
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from downloader import download

# Function that verifies if USER.ID is the same as ALLOWED one
def autho(update : Update) -> bool:
    user = update.effective_user # extract user id
    if user is None or ALLOWED_ID is None:
        return False
    is_allowed = user.id in ALLOWED_ID
    return False if not is_allowed else True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    testo = (
    "🎬 *TikTok Downloader Bot*\n\n"
    "Inviami il link di un video TikTok e te lo mando direttamente qui in chat.\n\n"
    "📌 *Come funziona*\n"
    "• Incolla l'URL del video (anche link brevi `vm.tiktok.com` o `vt.tiktok.com`)\n"
    "• Attendi il completamento del download\n"
    "• Ricevi il video pronto da guardare o inoltrare\n\n"
    "⚠️ *Limiti & note*\n"
    "• Dimensione massima supportata: *50 MB* (limite di Telegram)\n"
    "• Alcuni contenuti privati o protetti potrebbero richiedere autenticazione\n\n"
    "Pronto quando vuoi: mandami pure il primo link! 🚀"
    )
    await update.message.reply_text(testo,parse_mode="Markdown")
    path_video = None

async def tiktok(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    MAX_SIZE = 50 * 1024 * 1024 # telegram can only send max 50mb videos
    URL = update.message.text.strip().split() if update.message and update.message.text else None
    if URL:
        try:
            path_video = download(URL[1])
            if path_video.stat().st_size > MAX_SIZE:
                await update.message.reply_text(f"Error: File Maggiore di 50mb")
            else:
                with path_video.open("rb") as video_file:
                    await update.message.reply_text(f"Video Downloading from {URL} ⏱️")
                    await update.message.reply_video(path_video)
                    await update.message.reply_text(f"Success! Video downloaded from {URL} ✅") 
        except RuntimeError as err:
            await update.message.reply_text(f"Error: {err}")
            return
        finally:
            if path_video:
                path_video.unlink(missing_ok=True) #cancella i file su disco 
    else:
        await update.message.reply_text(f"Error: {URL}, URL Nullo")
    



def main() -> None:
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("tiktok",tiktok))
    app.run_polling()


if __name__ == "__main__":
    main()