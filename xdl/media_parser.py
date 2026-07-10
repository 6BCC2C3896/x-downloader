"""Extract media items from X tweet result objects."""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass
class MediaItem:
    tweet_id: str
    author_id: str
    author_screen_name: str
    author_full_name: str
    url: str
    filename: str
    media_type: str  # "photo" | "animated_gif" | "video"
    tweet_text: str = ""
    tweet_created_at: str = ""


def _safe_name(name: str) -> str:
    """Strip characters that are invalid in Windows/macOS/Linux folder names."""
    invalid = r'\/:*?"<>|'
    for ch in invalid:
        name = name.replace(ch, "")
    name = " ".join(name.split())  # collapse whitespace
    return name.strip() or "unknown"


def _orig_image_url(base_url: str) -> str:
    """Append/merge ``?name=orig`` onto *base_url* without producing malformed URLs.

    X image URLs occasionally carry an existing query string (e.g.
    ``?format=jpg&name=small``). Naively appending ``?name=orig`` produces
    ``...?name=small?name=orig`` which is invalid. Parse, merge, and rebuild.
    """
    if not base_url:
        return base_url
    parts = urllib.parse.urlsplit(base_url)
    query = urllib.parse.parse_qsl(parts.query)
    # Replace any existing name= so we request full resolution
    query = [(k, v) for k, v in query if k != "name"]
    query.append(("name", "orig"))
    return urllib.parse.urlunsplit(
        parts._replace(query=urllib.parse.urlencode(query))
    )


def _extract_media_from_tweet(
    tweet: dict,
    include_retweets: bool,
    include_quotes: bool,
    seen_tweet_ids: set[str],
) -> list[MediaItem]:
    """Recursively extract media from a single normalized tweet dict.

    Follows ``retweeted_status_result`` and ``quoted_status_result`` when the
    corresponding flags are set, so retweets and quotes are no longer silently
    dropped. *seen_tweet_ids* prevents infinite loops on pathological/cyclic
    tweet graphs and dedupes the same inner tweet appearing via both paths.
    """
    legacy: dict = tweet.get("legacy", {})
    tweet_id: str = legacy.get("id_str", "")

    # Author info lives in core.user_results.result
    # X moved screen_name from result.legacy to result.core in newer API
    core = tweet.get("core", {})
    user_result = core.get("user_results", {}).get("result", {})
    user_legacy = user_result.get("legacy", {})
    author_id: str = (
        user_result.get("rest_id")
        or user_legacy.get("id_str")
        or legacy.get("user_id_str", "")
    )
    author_screen: str = (
        user_result.get("core", {}).get("screen_name")
        or user_legacy.get("screen_name")
        or author_id
    )
    author_full: str = _safe_name(
        user_result.get("core", {}).get("name")
        or user_legacy.get("name")
        or author_screen
    )

    media_list: list[dict] = legacy.get("extended_entities", {}).get("media", [])
    items: list[MediaItem] = []
    tweet_text: str = legacy.get("full_text", "")
    tweet_created_at: str = legacy.get("created_at", "")

    for idx, media in enumerate(media_list):
        mtype = media.get("type", "")

        if mtype == "photo":
            base_url: str = media.get("media_url_https", "")
            if not base_url:
                continue
            ext = PurePosixPath(base_url).suffix.lstrip(".") or "jpg"
            url = _orig_image_url(base_url)
            items.append(MediaItem(
                tweet_id=tweet_id,
                author_id=author_id,
                author_screen_name=author_screen,
                author_full_name=author_full,
                url=url,
                filename=f"{tweet_id}_{idx:02d}.{ext}",
                media_type="photo",
                tweet_text=tweet_text,
                tweet_created_at=tweet_created_at,
            ))

        elif mtype in ("animated_gif", "video"):
            variants: list[dict] = media.get("video_info", {}).get("variants", [])
            mp4s = [v for v in variants if v.get("content_type") == "video/mp4"]
            if not mp4s:
                continue
            # Pick the highest-bitrate variant for both videos and GIFs so
            # animated_gif no longer silently picks the first (often lower
            # quality) variant.
            best = max(mp4s, key=lambda v: v.get("bitrate", 0))
            items.append(MediaItem(
                tweet_id=tweet_id,
                author_id=author_id,
                author_screen_name=author_screen,
                author_full_name=author_full,
                url=best["url"],
                filename=f"{tweet_id}_{idx:02d}.mp4",
                media_type=mtype,
                tweet_text=tweet_text,
                tweet_created_at=tweet_created_at,
            ))

    # Recurse into retweet and quote tweet to pick up their media too.
    # The retweet/quote's own tweet_id is used for the MediaItem, so files
    # are still keyed by the original content's tweet (avoiding collisions
    # when the same media is retweeted by multiple users).
    if include_retweets:
        rt = legacy.get("retweeted_status_result", {}).get("result")
        if rt:
            inner = _normalize(rt)
            if inner:
                inner_id = inner.get("legacy", {}).get("id_str", "")
                if inner_id and inner_id not in seen_tweet_ids:
                    seen_tweet_ids.add(inner_id)
                    items.extend(_extract_media_from_tweet(
                        inner, include_retweets, include_quotes, seen_tweet_ids
                    ))

    if include_quotes:
        qt = legacy.get("quoted_status_result", {}).get("result")
        if qt:
            inner = _normalize(qt)
            if inner:
                inner_id = inner.get("legacy", {}).get("id_str", "")
                if inner_id and inner_id not in seen_tweet_ids:
                    seen_tweet_ids.add(inner_id)
                    items.extend(_extract_media_from_tweet(
                        inner, include_retweets, include_quotes, seen_tweet_ids
                    ))

    return items


def extract_media(
    tweet_result: dict,
    *,
    include_retweets: bool = True,
    include_quotes: bool = True,
) -> list[MediaItem]:
    """Return all downloadable media items from a raw tweet result dict.

    *include_retweets* / *include_quotes* control whether media embedded in
    retweeted or quoted tweets is also extracted. Both default to True so that
    no media is silently dropped; pass False to match the old behaviour (which
    only read the outer tweet's own ``extended_entities``).
    """
    tweet = _normalize(tweet_result)
    if not tweet:
        return []
    seen: set[str] = set()
    tweet_id = tweet.get("legacy", {}).get("id_str", "")
    if tweet_id:
        seen.add(tweet_id)
    return _extract_media_from_tweet(
        tweet, include_retweets, include_quotes, seen
    )


def _normalize(tweet_result: dict) -> dict | None:
    """Unwrap TweetWithVisibilityResults and similar wrappers."""
    typename = tweet_result.get("__typename", "")
    if typename == "TweetWithVisibilityResults":
        return tweet_result.get("tweet", {})
    if typename in ("Tweet", ""):
        return tweet_result
    return None
