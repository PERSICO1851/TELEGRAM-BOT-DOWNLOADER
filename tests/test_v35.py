import os
import sys
import tempfile
import time
import unittest
from http.cookiejar import Cookie, MozillaCookieJar
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))
os.environ.setdefault("TOKEN", "test-token")
os.environ.setdefault("ID_TELEGRAM", "123456789")

import bot
import downloader
from config import ALLOWED_ID


class FakeStatusMessage:
    chat_id = 100
    message_id = 200

    def __init__(self):
        self.text = ""
        self.reply_markup = None

    async def edit_text(self, text, **kwargs):
        self.text = text
        self.reply_markup = kwargs.get("reply_markup")


class FakeMessage:
    chat_id = 100

    def __init__(self):
        self.status = FakeStatusMessage()

    async def reply_text(self, text, **kwargs):
        self.status.text = text
        self.status.reply_markup = kwargs.get("reply_markup")
        return self.status


class DownloaderTests(unittest.TestCase):
    def test_preview_reads_provider_metadata_without_downloading(self):
        ydl = MagicMock()
        ydl.__enter__.return_value = ydl
        ydl.extract_info.return_value = {
            "title": "Sample clip", "extractor_key": "Example", "duration": 42,
            "filesize_approx": 2_000_000,
        }
        with patch.object(downloader.yt_dlp, "YoutubeDL", return_value=ydl) as factory:
            result = downloader.preview_media("https://example.com/watch/1")

        self.assertEqual(result["provider"], "Example")
        self.assertEqual(result["title"], "Sample clip")
        ydl.extract_info.assert_called_once_with("https://example.com/watch/1", download=False)
        self.assertTrue(factory.call_args.args[0]["skip_download"])

    def test_download_uses_quality_cap_and_selected_cookie(self):
        ydl = MagicMock()
        ydl.__enter__.return_value = ydl
        ydl.extract_info.return_value = {"id": "clip-1"}
        ydl.prepare_filename.return_value = "/tmp/clip-1.mp4"
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(downloader, "TEMP_DIR", Path(temp_dir)):
                with patch.object(downloader.yt_dlp, "YoutubeDL", return_value=ydl) as factory:
                    result = downloader.download("https://example.com/watch/1", "/tmp/session.txt", "720")

        self.assertEqual(result, Path("/tmp/clip-1.mp4"))
        options = factory.call_args.args[0]
        self.assertEqual(options["cookiefile"], "/tmp/session.txt")
        self.assertEqual(options["format"], "best[height<=720]/best")
        self.assertTrue(options["noprogress"])

    def test_default_quality_selects_best_available_format(self):
        ydl = MagicMock()
        ydl.__enter__.return_value = ydl
        ydl.extract_info.return_value = {"id": "clip-1"}
        ydl.prepare_filename.return_value = "/tmp/clip-1.mp4"
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(downloader, "TEMP_DIR", Path(temp_dir)):
                with patch.object(downloader.yt_dlp, "YoutubeDL", return_value=ydl) as factory:
                    downloader.download("https://example.com/watch/1")
        self.assertEqual(factory.call_args.args[0]["format"], "bestvideo*+bestaudio/best")

    def test_local_media_urls_are_rejected(self):
        with self.assertRaises(ValueError):
            downloader.preview_media("http://127.0.0.1/private.mp4")

    def test_cleanup_removes_all_files_from_download_request(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            prefix = "a" * 32
            files = [temp_path / f"{prefix}-clip.mp4", temp_path / f"{prefix}-clip.f137.mp4"]
            unrelated = temp_path / "keep-me.txt"
            for path in [*files, unrelated]:
                path.write_bytes(b"x")
            with patch.object(downloader, "TEMP_DIR", temp_path):
                downloader.cleanup_download(files[0])
            self.assertFalse(any(path.exists() for path in files))
            self.assertTrue(unrelated.exists())


class CookieStoreTests(unittest.TestCase):
    @staticmethod
    def cookie(domain, value, expires, name="sessionid"):
        return Cookie(
            0, name, value, None, False, domain, True, domain.startswith("."),
            "/", True, True, expires, False, None, None, {"HttpOnly": None}, False,
        )

    def test_merge_replaces_duplicates_and_removes_expired_cookies(self):
        now = int(time.time())
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            first = folder / "first.txt"
            second = folder / "second.txt"
            target = folder / "combined.txt"
            for path, cookies in (
                (first, [self.cookie(".example.com", "old", now + 3600),
                         self.cookie(".example.com", "stale", now - 60, "old-cookie")]),
                (second, [self.cookie("example.com", "new", now + 7200)]),
            ):
                jar = MozillaCookieJar(str(path))
                for cookie in cookies:
                    jar.set_cookie(cookie)
                jar.save(ignore_discard=True, ignore_expires=True)

            stats = bot.merge_cookie_files([first, second], target)
            merged = MozillaCookieJar(str(target))
            merged.load(ignore_discard=True, ignore_expires=False)

        self.assertEqual(stats, {"active": 1, "duplicates": 1, "expired": 1})
        self.assertEqual([cookie.value for cookie in merged], ["new"])


class BotUiTests(unittest.TestCase):
    def test_progress_card_shows_animated_stages_and_elapsed_time(self):
        card = bot.progress_text("Universal download", "Downloading media", 1, 3, "⠹", 73)
        self.assertIn("33%", card)
        self.assertIn("FETCH", card)
        self.assertIn("PROCESS", card)
        self.assertIn("SEND", card)
        self.assertIn("01:13", card)

    def test_settings_keyboard_exposes_each_quality(self):
        markup = bot.panel_keyboard("settings", "720")
        callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
        self.assertEqual(
            [value for value in callbacks if value and value.startswith("quality:")],
            ["quality:max", "quality:1080", "quality:720", "quality:480"],
        )

    def test_pasted_link_creates_a_metadata_preview_and_confirmation(self):
        allowed_user = ALLOWED_ID[0]
        message = FakeMessage()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=allowed_user),
            effective_message=message,
        )
        context = SimpleNamespace(args=["https://example.com/watch/1"], user_data={})
        info = {"title": "A clip", "provider": "Example", "duration": 12, "size": 500_000}

        async def run():
            with patch.object(bot, "preview_media", return_value=info):
                await bot.universal_download(update, context)

        import asyncio
        asyncio.run(run())

        self.assertIn("A clip", message.status.text)
        self.assertIn("Example", message.status.text)
        self.assertIn("12", message.status.text)
        self.assertIn("Maximum", message.status.text)
        self.assertEqual(len(message.status.reply_markup.inline_keyboard[0]), 2)
        self.assertIn("pending_download", context.user_data)


if __name__ == "__main__":
    unittest.main()
