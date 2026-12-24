from pathlib import Path
import os 
from dotenv import load_dotenv

load_dotenv(".env")

TOKEN = os.getenv("TOKEN")
if not TOKEN:
    raise ValueError("No token found!")

user_id = os.getenv("ID_TELEGRAM")
ALLOWED_ID = [int(user) for user in user_id.split(",")] if user_id else None
cookies = os.getenv("COOKIES")

BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR/"temp"
TEMP_DIR.mkdir(exist_ok=True)

instagram_cookies = Path(os.getenv("INSTAGRAM_COOKIES") or "cookies.txt").expanduser()
INSTAGRAM_COOKIES = BASE_DIR / instagram_cookies
INSTAGRAM_SESSIONS_DIR = BASE_DIR / "sessions"
