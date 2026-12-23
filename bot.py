from config import ALLOWED_ID,TOKEN,TEMP_DIR
from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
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
        BotCommand("tiktok","Download a tiktok video: /tiktok [URL]"),
        BotCommand("tikmult","Download multiple tiktok videos separate by space: /tikmult [] []")
    ])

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
    URL = update.message.text.strip().split() if update.message and update.message.text else []
    if URL and len(URL) > 1:
        try:
            path_video = download(URL[1])
            await update.message.reply_text(f"⏳ *Download avviato*\nSto scaricando il video da `{URL[1]}`…", parse_mode="Markdown")
            if path_video.stat().st_size > MAX_SIZE:
                await update.message.reply_text("⚠️ *File troppo grande*\nIl video supera il limite di 50 MB.", parse_mode="Markdown")
            else:
                with path_video.open("rb") as video_file:
                    await update.message.reply_video(path_video)
                    await update.message.reply_text(f"✅ *Download completato*\nVideo scaricato da `{URL[1]}`.", parse_mode="Markdown") 
        except RuntimeError as err:
            await update.message.reply_text("❌ *Download non riuscito*\nControlla il link e riprova.", parse_mode="Markdown")
            return
        finally:
            if path_video:
                path_video.unlink(missing_ok=True) #cancella i file su disco 
    else:
        await update.message.reply_text("⚠️ *Link mancante*\nUsa `/tiktok URL` e inserisci il link del video.", parse_mode="Markdown")
    
async def tikmult(update: Update,context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    texts = update.message.text.strip().split() if update.message and update.message.text else []
    if texts[1:] == []:
        await update.message.reply_text("⚠️ *Link mancanti*\nUsa `/tikmult URL1 URL2` e inserisci almeno due link.", parse_mode="Markdown")
        return
    else:
        urls = texts[1:]
    counter = 1
    if urls and len(urls) > 1:
        for url in urls:
            if url:
                try:
                    path_video = download(url)
                    await update.message.reply_text(f"⏳ *Video {counter}: download avviato*\n`{url}`", parse_mode="Markdown")
                    MAX_SIZE = 50 * 1024 * 1024
                    if path_video.stat().st_size > MAX_SIZE:
                        await update.message.reply_text(f"⚠️ *Video {counter} troppo grande*\nIl file supera il limite di 50 MB.", parse_mode="Markdown")
                    else:
                        with path_video.open("rb") as video_file:
                            await update.message.reply_video(video_file)
                            await update.message.reply_text(f"✅ *Video {counter}: download completato*\n`{url}`", parse_mode="Markdown") 
                except RuntimeError as err:
                    await update.message.reply_text(f"❌ *Video {counter}: download non riuscito*\nControlla il link e riprova.", parse_mode="Markdown")
                    continue
                finally:
                    counter += 1
                    if path_video:
                        path_video.unlink(missing_ok=True) #cancella i file su disco 
    else:
        await update.message.reply_text("⚠️ *Link non validi*\nUsa `/tikmult URL1 URL2` e inserisci almeno due link.", parse_mode="Markdown")



def main() -> None:
    app = (Application
           .builder()
           .token(TOKEN)
            .connect_timeout(20)
            .write_timeout(120)
            .read_timeout(60)
           .post_init(post_init)
           .build()
           )
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("tiktok",tiktok))
    app.add_handler(CommandHandler("tikmult",tikmult))
    app.run_polling()


if __name__ == "__main__":
    main()