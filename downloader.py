from pathlib import Path
from http.cookiejar import MozillaCookieJar, LoadError
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from urllib.parse import urlsplit
import yt_dlp
from yt_dlp.utils import DownloadError
from config import TEMP_DIR,cookies,INSTAGRAM_COOKIES,INSTAGRAM_SESSIONS_DIR
import instaloader
from instaloader.exceptions import (
    AbortDownloadException, BadResponseException, InstaloaderException, LoginRequiredException,
    PrivateProfileNotFollowedException, ProfileNotExistsException, TooManyRequestsException,
    QueryReturnedForbiddenException, QueryReturnedBadRequestException, ConnectionException,
)
import instagram_compat  # Applies the tested 4.16.x stories/highlights query backport.

logger = logging.getLogger(__name__)


def download(URL, cookie_file: str | None = None) -> Path:
    parsed = urlsplit(URL)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use a public HTTP or HTTPS media link.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Links to local or private hosts are not supported.")
    try:
        import ipaddress
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        address = None
    if address is not None and (not address.is_global):
        raise ValueError("Links to local or private hosts are not supported.")
    selected_cookies = cookie_file if cookie_file is not None else cookies
    output_prefix = uuid.uuid4().hex
    ydl_opts = {
    "outtmpl": str(TEMP_DIR / f"{output_prefix}-%(id)s.%(ext)s"),
    "noplaylist": True,
    "quiet": True,
    "socket_timeout": 600,
    "cookiefile" : selected_cookies,
    "allowed_protocols": ["http", "https", "ftp", "ftps", "m3u8", "m3u8_native", "http_dash_segments", "dash"],
    }
    file_path = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(URL,download=True)
            file_path = Path(ydl.prepare_filename(info))
    except DownloadError as err:
        for partial in TEMP_DIR.glob(f"{output_prefix}-*"):
            if partial.is_file():
                partial.unlink(missing_ok=True)
        raise RuntimeError(f"Download failed: {err}")

    return file_path


def download_with_cookie_fallback(URL: str, user_id: int) -> Path:
    """Try the configured default cookies first, then this user's added cookie sessions."""
    cookie_files: list[str | None] = [cookies] if cookies else []
    prefix = f"telegram-{user_id}-"
    if INSTAGRAM_SESSIONS_DIR.is_dir():
        cookie_files.extend(
            str(path) for path in sorted(INSTAGRAM_SESSIONS_DIR.glob(f"{prefix}*.txt"))
            if path.is_file() and str(path) != cookies
        )
    cookie_files.append(None)
    last_error: Exception | None = None
    for cookie_file in cookie_files:
        try:
            return download(URL, cookie_file)
        except (RuntimeError, ValueError, OSError) as err:
            last_error = err
    if last_error is not None:
        raise last_error
    raise RuntimeError("No cookie session could download this link.")


def download_tiktok_post(url: str, destination: Path, cover_only: bool = False) -> list[Path]:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password or not (
        host == "tiktok.com" or host.endswith(".tiktok.com")
    ):
        raise ValueError("Use an HTTPS TikTok post link.")
    if not (
        host in {"vm.tiktok.com", "vt.tiktok.com"}
        or re.search(r"/(?:video|photo)/\d+", parsed.path)
        or parsed.path.startswith("/t/")
    ):
        raise ValueError("Use a link to a single TikTok video or photo post.")

    destination.mkdir(parents=True, exist_ok=True)
    options = [
        sys.executable, "-m", "gallery_dl", "--config-ignore", "--no-input",
        "--no-colors", "--quiet", "--directory", str(destination),
        "-o", "extractor.tiktok.audio=false",
        "-o", "extractor.tiktok.subtitles=false",
        "-o", f"extractor.tiktok.covers={'true' if cover_only else 'false'}",
        "-o", f"extractor.tiktok.photos={'false' if cover_only else 'true'}",
        "-o", f"extractor.tiktok.videos={'false' if cover_only else 'true'}",
    ]
    if cookies:
        cookie_path = Path(cookies).expanduser()
        if not cookie_path.is_file():
            raise RuntimeError("The configured TikTok cookie file could not be found.")
        options.extend(["--cookies", str(cookie_path.resolve())])
    try:
        result = subprocess.run(
            [*options, "--", url], capture_output=True, text=True, timeout=1800, check=False
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("TikTok download timed out.") from None
    files = sorted(
        path for path in destination.rglob("*")
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".avif", ".mp4", ".webm"}
    )
    if result.returncode or not files:
        raise RuntimeError(
            "No video cover was available." if cover_only
            else "TikTok could not provide this post. Check the link and access permissions."
        )
    return files


def is_instagram_timeout(err: Exception) -> bool:
    detail = str(err).lower()
    return isinstance(err, TimeoutError) or "timed out" in detail or "timeout" in detail


def instagram_error_message(err: Exception) -> str:
    detail = str(err).lower()
    if "checkpoint_required" in detail or "challenge_required" in detail:
        return "Instagram requires account verification. Open Instagram and review the account before retrying."
    if "feedback_required" in detail or "try again later" in detail:
        return "Instagram requested a pause. Wait before retrying."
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
        return "Instagram rejected the request (HTTP 400). The request may be invalid or restricted."
    if isinstance(err, BadResponseException):
        return "Instagram returned an unexpected response. Check the Instaloader version and retry later."
    if "302" in detail or "redirected to login" in detail:
        return "Instagram redirected this session. Re-export a fresh cookie file while logged into Instagram, then upload it with /addcookies NAME."
    if any(code in detail for code in ("500", "502", "503", "504")):
        return "Instagram returned a server error. Try again later."
    if isinstance(err, ConnectionException):
        reason = " ".join(str(err).split())
        return f"Instagram connection failed: {reason[:300]}"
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


def _inloader_single(profile: str, mode: str, destination: Path | None = None,
                     session: str | None = None, warnings: list[str] | None = None,
                     session_owner: int | None = None) -> Path:
    if mode not in {"allpost", "userprofile", "highlights", "highlightcovers", "stories"}:
        raise ValueError("Invalid Instagram mode.")
    profile = profile.removeprefix("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", profile) or profile in {".", ".."}:
        raise ValueError("Invalid Instagram username.")
    if session is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", session):
        raise ValueError("Invalid session name.")

    if session_owner is not None and session is not None:
        private_file = INSTAGRAM_SESSIONS_DIR / f"telegram-{session_owner}-{session}.txt"
        cookie_file = private_file if private_file.is_file() else INSTAGRAM_SESSIONS_DIR / f"{session}.txt"
    else:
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
        max_connection_attempts=3,
        sanitize_paths=True,
        quiet=True,
    )
    stage = "session validation"
    try:
        L.load_session("", instagram_cookies)
        username = L.test_login()
        if not username:
            # Instagram's login probe can fail even when the browser session cookies
            # are usable (for example when its profile GraphQL probe is restricted).
            # Continue with the account ID from the required ds_user_id cookie and let
            # the requested profile operation determine whether Instagram accepts it.
            username = instagram_cookies["ds_user_id"]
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
            case "highlights" | "highlightcovers":
                try:
                    stage = "highlights listing"
                    for highlight in L.get_highlights(target):
                        stage = "highlight media download"
                        highlight_target = Path(target.username) / str(highlight.unique_id)
                        L.download_highlight_cover(highlight, highlight_target)
                        if mode == "highlights":
                            for item in highlight.get_items():
                                L.download_storyitem(item, highlight_target)
                        stage = "highlights listing"
                except (KeyError, IndexError) as err:
                    raise BadResponseException("Unexpected highlights response.") from err
            case "stories":
                stage = "stories download"
                attempt = 0
                while True:
                    try:
                        L.download_stories(userids=[target], filename_target=target.username)
                        break
                    except ConnectionException as err:
                        detail = str(err).lower()
                        if re.search(r"\b(?:302|400|401|403|404)\b", detail) and not re.search(r"\b429\b", detail):
                            raise
                        attempt += 1
                        delay = min(300, 10 * (2 ** min(attempt - 1, 5)))
                        if isinstance(err, TooManyRequestsException) or re.search(r"\b429\b", detail):
                            delay = max(delay, 300)
                        logger.warning(
                            "Instagram Stories connection failed; retrying in %s seconds (attempt %s).",
                            delay, attempt + 1,
                        )
                        time.sleep(delay)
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


def inloader(profile: str, mode: str, destination: Path | None = None,
             session: str | None = None, warnings: list[str] | None = None,
             session_owner: int | None = None) -> Path:
    # Explicit session selection remains supported. Without one, try the configured
    # Instagram cookie file first and then all sessions uploaded by this Telegram user.
    if session is not None or session_owner is None:
        return _inloader_single(profile, mode, destination, session, warnings, session_owner)

    sessions: list[str | None] = [None]
    prefix = f"telegram-{session_owner}-"
    if INSTAGRAM_SESSIONS_DIR.is_dir():
        sessions.extend(
            path.stem.removeprefix(prefix)
            for path in sorted(INSTAGRAM_SESSIONS_DIR.glob(f"{prefix}*.txt"))
            if path.is_file()
        )

    failures: list[str] = []
    for candidate in sessions:
        try:
            return _inloader_single(profile, mode, destination, candidate, warnings, session_owner)
        except (RuntimeError, InstaloaderException, OSError) as err:
            failures.append(str(err))
            logger.warning("Instagram session attempt failed; trying the next available session.")
    detail = failures[-1] if failures else "No Instagram cookie session is configured."
    raise RuntimeError(f"All available Instagram sessions failed. Last result: {detail}")
