from pathlib import Path
import os 
from dotenv import load_dotenv

load_dotenv(".env")

TOKEN = os.getenv("TOKEN")
if not TOKEN:
    raise ValueError("Nessun Token trovato!")

user_id = os.getenv("ID_TELEGRAM")
ALLOWED_ID = int(user_id) if user_id else None

BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR/"temp"
TEMP_DIR.mkdir(exist_ok=True)