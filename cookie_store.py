"""Merge Netscape cookie files into one private, deduplicated cookie jar."""

from __future__ import annotations

import os
import secrets
import time
from http.cookiejar import Cookie, MozillaCookieJar, LoadError
from pathlib import Path
from typing import Iterable


def merge_cookie_files(sources: Iterable[Path], destination: Path) -> dict[str, int]:
    """Merge cookie sources, keep the newest duplicate, and omit expired cookies."""
    merged: dict[tuple[str, str, str], Cookie] = {}
    duplicates = expired = 0
    now = time.time()

    for source in sources:
        source = Path(source).expanduser()
        if not source.is_file():
            continue
        jar = MozillaCookieJar(str(source))
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except (OSError, LoadError) as err:
            raise ValueError("A cookie source is not a readable Netscape cookie file.") from err
        for cookie in jar:
            if cookie.is_expired(now):
                expired += 1
                continue
            key = (cookie.domain.lstrip(".").lower(), cookie.path or "/", cookie.name)
            if key in merged:
                duplicates += 1
            merged[key] = cookie

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{secrets.token_hex(8)}.tmp")
    output = MozillaCookieJar(str(temporary))
    for key in sorted(merged):
        output.set_cookie(merged[key])
    try:
        output.save(ignore_discard=True, ignore_expires=False)
        os.chmod(temporary, 0o600)
        temporary.replace(destination)
        os.chmod(destination, 0o600)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise

    return {"active": len(merged), "duplicates": duplicates, "expired": expired}
