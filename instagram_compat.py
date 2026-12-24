"""Backport Instaloader's current web queries for stories and highlights.

Based on upstream Instaloader PR #2801. The patch is only applied to the
4.16.x series; newer Instaloader releases can use their bundled methods.
"""

from __future__ import annotations

from typing import Any

import instaloader
from instaloader.exceptions import BadResponseException
from instaloader.instaloader import _requires_login
from instaloader.nodeiterator import NodeIterator
from instaloader.structures import Highlight, Profile, Story


def _normalize_story_item(item: dict[str, Any]) -> dict[str, Any]:
    is_video = item["media_type"] == 2
    candidates = sorted(
        (item.get("image_versions2") or {}).get("candidates") or [],
        key=lambda candidate: (candidate.get("width") or 0) * (candidate.get("height") or 0),
    )
    video_versions = list(reversed(item.get("video_versions") or []))
    caption = item.get("caption")
    return {
        **item,
        "id": str(item["pk"]),
        "owner": {"id": str(item["user"]["pk"])},
        "__typename": "GraphStoryVideo" if is_video else "GraphStoryImage",
        "is_video": is_video,
        "taken_at_timestamp": item["taken_at"],
        "expiring_at_timestamp": item["expiring_at"],
        "display_resources": [
            {
                "src": candidate["url"],
                "config_width": candidate.get("width"),
                "config_height": candidate.get("height"),
            }
            for candidate in candidates
        ],
        "video_resources": [{"src": version["url"]} for version in video_versions],
        "caption": caption.get("text") if isinstance(caption, dict) else None,
    }


def _reels_media(context: Any, reel_ids: list[str]) -> list[dict[str, Any]]:
    data = context.doc_id_graphql_query(
        # PolarisStoriesV3ReelPageStandaloneQuery
        "29341065465524437",
        {
            "media_id": None,
            "reel_ids_arr": reel_ids,
            "__relay_internal__pv__PolarisCommunityNoteStoriesLabelEnabledrelayprovider": True,
        },
        web_api=True,
    )["data"]["xdt_api__v1__feed__reels_media"]
    if data is None:
        raise BadResponseException("Bad reels media JSON.")
    return [
        dict(reel, items=[_normalize_story_item(item) for item in reel["items"]])
        for reel in data["reels_media"]
    ]


def _normalize_highlight(node: dict[str, Any]) -> dict[str, Any]:
    cover_url = node["cover_media"]["cropped_image_version"]["url"]
    return {
        **node,
        "id": node["id"].removeprefix("highlight:"),
        "owner": node["user"],
        "cover_media": {"thumbnail_src": cover_url},
        "cover_media_cropped_thumbnail": {"url": cover_url},
    }


def _get_stories(self, userids: list[int] | None = None):
    if not userids:
        data = self.context.doc_id_graphql_query(
            # PolarisStoriesV3TrayContainerQuery
            "38657722893875056",
            {"data": {"is_following_feed": False, "reason": "web_home"}},
            web_api=True,
        )["data"]["xdt_api__v1__feed__reels_tray"]
        if data is None:
            raise BadResponseException("Bad stories reel JSON.")
        userids = [int(reel["user"]["pk"]) for reel in data["tray"]]

    for offset in range(0, len(userids), 30):
        reels = _reels_media(self.context, [str(userid) for userid in userids[offset:offset + 30]])
        yield from (Story(self.context, reel) for reel in reels)


@_requires_login
def _get_highlights(self, user):
    userid = user if isinstance(user, int) else user.userid
    owner = user if isinstance(user, Profile) else None
    yield from NodeIterator(
        context=self.context,
        query_hash=None,
        edge_extractor=lambda data: data["data"]["highlights"],
        node_wrapper=lambda node: Highlight(self.context, _normalize_highlight(node), owner),
        query_variables={"user_id": str(userid)},
        # ProfileStoryHighlightsTrayContentQuery_connection
        doc_id="38168009559465141",
        web_api=True,
    )


def _has_public_story(self) -> bool:
    if self._has_public_story is None:
        self._obtain_metadata()
        self._has_public_story = bool(self._node.get("latest_reel_media"))
    return self._has_public_story


def _fetch_highlight_items(self) -> None:
    if not self._items:
        self._items = _reels_media(self._context, [f"highlight:{self.unique_id}"])[0]["items"]


def apply() -> None:
    if not getattr(instaloader, "__version__", "").startswith("4.16."):
        return
    instaloader.Instaloader.get_stories = _get_stories
    instaloader.Instaloader.get_highlights = _get_highlights
    Profile.has_public_story = property(_has_public_story)
    Highlight._fetch_items = _fetch_highlight_items


apply()
