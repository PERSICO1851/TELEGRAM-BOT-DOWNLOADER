"""Store only the IDs and dates of media messages seen by the bot."""

import sqlite3
import time
from contextlib import closing

from config import TEMP_DIR

INDEX = TEMP_DIR / "media-index.sqlite3"
DELETE_WINDOW = 48 * 60 * 60


def _connect():
    db = sqlite3.connect(INDEX)
    db.execute(
        "CREATE TABLE IF NOT EXISTS media ("
        "chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, "
        "sent_at REAL NOT NULL, PRIMARY KEY (chat_id, message_id))"
    )
    return db


def remember_media(message) -> None:
    if message is None or message.date is None:
        return
    with closing(_connect()) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO media VALUES (?, ?, ?)",
            (message.chat_id, message.message_id, message.date.timestamp()),
        )
        db.execute("DELETE FROM media WHERE sent_at < ?", (time.time() - DELETE_WINDOW,))


def known_media(chat_id: int) -> list[int]:
    with closing(_connect()) as db, db:
        db.execute("DELETE FROM media WHERE sent_at < ?", (time.time() - DELETE_WINDOW,))
        return [
            row[0] for row in db.execute(
                "SELECT message_id FROM media WHERE chat_id = ? ORDER BY message_id",
                (chat_id,),
            )
        ]


def forget_media(chat_id: int, message_id: int) -> None:
    with closing(_connect()) as db, db:
        db.execute(
            "DELETE FROM media WHERE chat_id = ? AND message_id = ?",
            (chat_id, message_id),
        )
