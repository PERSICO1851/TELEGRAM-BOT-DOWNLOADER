from pathlib import Path
import yt_dlp
from yt_dlp.utils import DownloadError
from config import TEMP_DIR,cookies
import instaloader



def download(URL) -> Path:
    ydl_opts = {
    "outtmpl": str(TEMP_DIR / "%(id)s.%(ext)s"),
    "noplaylist": True,
    "quiet": True,
    "cookiefile" : (cookies)
    }
    file_path = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(URL,download=True)
            file_path = Path(ydl.prepare_filename(info))
    except DownloadError as err:
        raise RuntimeError(f"Errore download TikTok: {err}")

    return file_path


def inloader(URL) -> Path:
    ...