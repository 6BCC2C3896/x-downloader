"""Tests for xdl.media_parser."""
from __future__ import annotations

from xdl.media_parser import MediaItem, extract_media


def _make_tweet(
    tweet_id: str,
    author_id: str = "123",
    screen_name: str = "testuser",
    name: str = "Test User",
    full_text: str = "",
    created_at: str = "",
    media_list: list | None = None,
    retweeted: dict | None = None,
    quoted: dict | None = None,
) -> dict:
    tweet = {
        "__typename": "Tweet",
        "legacy": {
            "id_str": tweet_id,
            "full_text": full_text,
            "created_at": created_at,
            "extended_entities": {"media": media_list or []},
        },
        "core": {
            "user_results": {
                "result": {
                    "rest_id": author_id,
                    "legacy": {
                        "screen_name": screen_name,
                        "name": name,
                    },
                }
            }
        },
    }
    if retweeted:
        tweet["legacy"]["retweeted_status_result"] = {"result": retweeted}
    if quoted:
        tweet["legacy"]["quoted_status_result"] = {"result": quoted}
    return tweet


def test_photo_extraction():
    tweet = _make_tweet(
        "1001",
        media_list=[
            {
                "type": "photo",
                "media_url_https": "https://pbs.twimg.com/media/foo.jpg",
            }
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 1
    assert items[0].media_type == "photo"
    assert items[0].filename == "1001_00.jpg"
    assert "name=orig" in items[0].url


def test_video_extraction_picks_best_bitrate():
    tweet = _make_tweet(
        "1002",
        media_list=[
            {
                "type": "video",
                "video_info": {
                    "variants": [
                        {"content_type": "video/mp4", "url": "https://v/1.mp4", "bitrate": 500},
                        {"content_type": "video/mp4", "url": "https://v/2.mp4", "bitrate": 2000},
                    ]
                },
            }
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 1
    assert items[0].media_type == "video"
    assert items[0].url == "https://v/2.mp4"
    assert items[0].filename == "1002_00.mp4"


def test_animated_gif_extraction():
    tweet = _make_tweet(
        "1003",
        media_list=[
            {
                "type": "animated_gif",
                "video_info": {
                    "variants": [
                        {"content_type": "video/mp4", "url": "https://v/gif.mp4", "bitrate": 100},
                    ]
                },
            }
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 1
    assert items[0].media_type == "animated_gif"
    assert items[0].filename == "1003_00.mp4"


def test_multiple_media():
    tweet = _make_tweet(
        "1004",
        media_list=[
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/a.jpg"},
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/b.png"},
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 2
    assert items[0].filename == "1004_00.jpg"
    assert items[1].filename == "1004_01.png"


def test_tweet_text_extraction():
    tweet = _make_tweet(
        "1005",
        full_text="Hello, world!",
        created_at="Mon Jan 01 00:00:00 +0000 2024",
        media_list=[
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/x.jpg"},
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 1
    assert items[0].tweet_text == "Hello, world!"
    assert items[0].tweet_created_at == "Mon Jan 01 00:00:00 +0000 2024"


def test_multiple_media_share_tweet_text():
    tweet = _make_tweet(
        "1006",
        full_text="Four pictures",
        media_list=[
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/a.jpg"},
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/b.jpg"},
        ],
    )
    items = extract_media(tweet)
    assert len(items) == 2
    assert items[0].tweet_text == "Four pictures"
    assert items[1].tweet_text == "Four pictures"
    assert items[0].tweet_id == items[1].tweet_id


def test_retweet_media_extraction():
    inner = _make_tweet(
        "2001",
        author_id="456",
        screen_name="original",
        name="Original Author",
        media_list=[{"type": "photo", "media_url_https": "https://pbs.twimg.com/media/rt.jpg"}],
    )
    outer = _make_tweet("3001", retweeted=inner)
    items = extract_media(outer)
    assert len(items) == 1
    assert items[0].tweet_id == "2001"
    assert items[0].author_screen_name == "original"


def test_quote_tweet_media_extraction():
    inner = _make_tweet(
        "2002",
        author_id="789",
        screen_name="quoted",
        name="Quoted Author",
        media_list=[{"type": "photo", "media_url_https": "https://pbs.twimg.com/media/qt.jpg"}],
    )
    outer = _make_tweet("3002", quoted=inner)
    items = extract_media(outer)
    assert len(items) == 1
    assert items[0].tweet_id == "2002"
    assert items[0].author_screen_name == "quoted"


def test_no_media():
    tweet = _make_tweet("4001")
    assert extract_media(tweet) == []


def test_visibility_results_wrapper():
    tweet = {
        "__typename": "TweetWithVisibilityResults",
        "tweet": _make_tweet(
            "5001",
            media_list=[{"type": "photo", "media_url_https": "https://pbs.twimg.com/media/w.jpg"}],
        ),
    }
    items = extract_media(tweet)
    assert len(items) == 1
    assert items[0].tweet_id == "5001"


def test_media_item_fields():
    tweet = _make_tweet(
        "6001",
        author_id="111",
        screen_name="screen",
        name="Full Name",
        media_list=[{"type": "photo", "media_url_https": "https://pbs.twimg.com/media/x.jpg"}],
    )
    item = extract_media(tweet)[0]
    assert isinstance(item, MediaItem)
    assert item.tweet_id == "6001"
    assert item.author_id == "111"
    assert item.author_screen_name == "screen"
    assert item.author_full_name == "Full Name"
    assert item.media_type == "photo"


def test_safe_name_cleans_invalid_chars():
    from xdl.media_parser import _safe_name

    assert _safe_name("Foo\nBar") == "Foo Bar"
    assert _safe_name('A/B:C*D?E"F\u003cG\u003eH|I') == "ABCDEFGHI"
    assert _safe_name("   ") == "unknown"
