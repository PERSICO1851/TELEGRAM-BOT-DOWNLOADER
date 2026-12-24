from pathlib import Path
from http.cookiejar import MozillaCookieJar, LoadError
import json
import re
import shutil
import tempfile
import yt_dlp
from yt_dlp.utils import DownloadError
from config import TEMP_DIR,cookies,INSTAGRAM_COOKIES,INSTAGRAM_SESSIONS_DIR
import instaloader
from instaloader.exceptions import (
    AbortDownloadException, InstaloaderException, LoginRequiredException,
    PrivateProfileNotFollowedException, ProfileNotExistsException, TooManyRequestsException,
    QueryReturnedForbiddenException, QueryReturnedBadRequestException,
)



def download(URL) -> Path:
    ydl_opts = {
    "outtmpl": str(TEMP_DIR / "%(id)s.%(ext)s"),
    "noplaylist": True,
    "quiet": True,
    "socket_timeout": 600,
    "cookiefile" : (cookies)
    }
    file_path = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(URL,download=True)
            file_path = Path(ydl.prepare_filename(info))
    except DownloadError as err:
        raise RuntimeError(f"TikTok download error: {err}")

    return file_path


def is_instagram_timeout(err: Exception) -> bool:
    detail = str(err).lower()
    return isinstance(err, TimeoutError) or "timed out" in detail or "timeout" in detail


def instagram_error_message(err: Exception) -> str:
    detail = str(err).lower()
    if isinstance(err, TooManyRequestsException) or "429" in detail or "too many requests" in detail:
        return "Instagram rate limit reached. Wait before retrying."
    if is_instagram_timeout(err):
        return "The Instagram request timed out. Check the connection and retry."
    if isinstance(err, QueryReturnedForbiddenException) or re.search(r"\b403\b", detail):
        return "Instagram returned HTTP 403 (Forbidden) for this request. A valid login does not guarantee access to this endpoint."
    if re.search(r"\b401\b", detail):
        return "Instagram returned HTTP 401 (Unauthorized). Check the session."
    if isinstance(err, LoginRequiredException):
        return "Instagram requires an authenticated session for this request."
    if isinstance(err, PrivateProfileNotFollowedException):
        return "The session does not have access to this private profile."
    if isinstance(err, ProfileNotExistsException):
        return "The Instagram profile was not found."
    if "404" in detail:
        return "Instagram returned HTTP 404 for this content or endpoint."
    if isinstance(err, QueryReturnedBadRequestException) or re.search(r"\b400\b", detail):
        return "Instagram rejected the request (HTTP 400). The endpoint may have changed."
    if any(code in detail for code in ("500", "502", "503", "504")):
        return "Instagram returned a server error. Try again later."
    if isinstance(err, PermissionError):
        return "The bot cannot write to the download directory."
    if isinstance(err, OSError):
        return "A file or network operation failed. Check disk space and connectivity."
    return f"Instagram request failed ({type(err).__name__})."


def is_instagram_output(path: Path) -> bool:
    return path.is_file() and (
        path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".mp4"}
        or path.name == "profile.json"
    )


def inloader(profile: str, mode: str, destination: Path | None = None,
             session: str | None = None, warnings: list[str] | None = None) -> Path:
    if mode not in {"allpost", "userprofile", "highlights", "stories"}:
        raise ValueError("Invalid Instagram mode.")
    profile = profile.removeprefix("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", profile) or profile in {".", ".."}:
        raise ValueError("Invalid Instagram username.")
    if session is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", session):
        raise ValueError("Invalid session name.")

    cookie_file = INSTAGRAM_COOKIES if session is None else INSTAGRAM_SESSIONS_DIR / f"{session}.txt"
    jar = MozillaCookieJar(str(cookie_file))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, LoadError):
        raise RuntimeError("Cannot read the Instagram Netscape cookie file.") from None

    instagram_cookies = {}
    for cookie in jar:
        domain = cookie.domain.lstrip(".").lower()
        if domain == "instagram.com" or domain.endswith(".instagram.com"):
            if cookie.name in instagram_cookies and instagram_cookies[cookie.name] != cookie.value:
                raise ValueError("Conflicting Instagram cookies; use one account per file.")
            instagram_cookies[cookie.name] = cookie.value
    if not all(instagram_cookies.get(key) for key in ("sessionid", "csrftoken", "ds_user_id")):
        raise RuntimeError("Instagram sessionid, csrftoken and ds_user_id cookies are required.")

    owned_directory = destination is None
    if destination is None:
        destination = Path(tempfile.mkdtemp(prefix="instagram-", dir=TEMP_DIR))
    else:
        destination = Path(destination)
        destination.mkdir(parents=True, exist_ok=True)

    L = instaloader.Instaloader(
        dirname_pattern=str(destination / "{target}"),
        filename_pattern="{date_utc}_UTC",
        download_video_thumbnails=False,
        save_metadata=False,
        post_metadata_txt_pattern="",
        storyitem_metadata_txt_pattern="",
        request_timeout=600,
        sanitize_paths=True,
        quiet=True,
    )
    stage = "session validation"
    try:
        L.load_session("", instagram_cookies)
        username = L.test_login()
        if not username:
            raise RuntimeError("Instagram session is invalid or expired.")
        L.load_session(username, instagram_cookies)
        L.context.raise_all_errors = True
        stage = "profile lookup"
        target = instaloader.Profile.from_username(L.context, profile)

        match mode:
            case "allpost":
                timeout_count = 0
                stage = "post listing"
                for post in target.get_posts():
                    stage = "post media download"
                    try:
                        L.download_post(post, target=target.username)
                    except (AbortDownloadException, InstaloaderException, OSError) as err:
                        if warnings is None or not is_instagram_timeout(err):
                            raise
                        timeout_count += 1
                        warnings.append("A post timed out; its available files may be incomplete.")
                        if timeout_count >= 3:
                            raise
                    stage = "post listing"
            case "userprofile":
                stage = "profile download"
                L.download_profilepic(target)
                folder = destination / target.username.lower()
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "profile.json").write_text(json.dumps({
                    "username": target.username,
                    "full_name": target.full_name,
                    "biography": target.biography,
                    "followers": target.followers,
                    "followees": target.followees,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
            case "highlights":
                stage = "highlights download"
                L.download_highlights(target)
            case "stories":
                stage = "stories download"
                L.download_stories(userids=[target], filename_target=target.username)
    except (AbortDownloadException, InstaloaderException, OSError) as err:
        reason = f"{stage}: {instagram_error_message(err)}"
        if warnings is not None and any(is_instagram_output(path) for path in destination.rglob("*")):
            warnings.append(f"{reason} Only the files downloaded so far will be sent.")
            return destination
        if owned_directory:
            shutil.rmtree(destination, ignore_errors=True)
        raise RuntimeError(reason) from err
    except Exception:
        if owned_directory:
            shutil.rmtree(destination, ignore_errors=True)
        raise
    finally:
        L.close()
    return destination
