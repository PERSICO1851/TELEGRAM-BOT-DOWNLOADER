from config import ALLOWED_ID,TOKEN,TEMP_DIR
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters


# Function that verifies if USER.ID is the same as ALLOWED one
def autho(update : Update) -> bool:
    user = update.effective_user # extract user id
    if user is None or ALLOWED_ID is None:
        return False
    return False if user.id != ALLOWED_ID else True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autho(update):
        return
    await update.message.reply_text("Bot Pronto.")






def main() -> None:
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.run_polling()


if __name__ == "__main__":
    main()