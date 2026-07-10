"""Tests for xdl.client timeline parsing."""
from __future__ import annotations

from xdl.client import _parse_timeline


def _make_entry(entry_id: str, kind: str, tweet_id: str = "", cursor_value: str = ""):
    if kind == "item":
        return {
            "entryId": entry_id,
            "content": {
                "entryType": "TimelineTimelineItem",
                "itemContent": {
                    "tweet_results": {
                        "result": {
                            "__typename": "Tweet",
                            "legacy": {"id_str": tweet_id},
                        }
                    }
                },
            },
        }
    if kind == "module":
        return {
            "entryId": entry_id,
            "content": {
                "entryType": "TimelineTimelineModule",
                "items": [
                    {
                        "item": {
                            "itemContent": {
                                "tweet_results": {
                                    "result": {
                                        "__typename": "Tweet",
                                        "legacy": {"id_str": tweet_id},
                                    }
                                }
                            }
                        }
                    }
                ],
            },
        }
    if kind == "cursor":
        return {
            "entryId": entry_id,
            "content": {"value": cursor_value},
        }
    return {"entryId": entry_id}


def _make_data(entries: list, timeline_key: str = "timeline"):
    return {
        "data": {
            "user": {
                "result": {
                    timeline_key: {
                        "timeline": {"instructions": [{"type": "TimelineAddEntries", "entries": entries}]}
                    }
                }
            }
        }
    }


def test_timeline_item_parsing():
    data = _make_data(
        [_make_entry("tweet-100", "item", "100")],
        timeline_key="timeline_v2",
    )
    tweets, cursor = _parse_timeline(data, ("data", "user", "result"))
    assert len(tweets) == 1
    assert tweets[0]["legacy"]["id_str"] == "100"
    assert cursor is None


def test_timeline_v2_and_v1():
    for key in ("timeline", "timeline_v2"):
        data = _make_data([_make_entry("tweet-200", "item", "200")], timeline_key=key)
        tweets, _ = _parse_timeline(data, ("data", "user", "result"))
        assert len(tweets) == 1


def test_module_parsing():
    data = _make_data(
        [_make_entry("grid-1", "module", "300")],
        timeline_key="timeline_v2",
    )
    tweets, _ = _parse_timeline(data, ("data", "user", "result"))
    assert len(tweets) == 1
    assert tweets[0]["legacy"]["id_str"] == "300"


def test_add_to_module_parsing():
    """UserMedia page 2+ uses TimelineAddToModule with moduleItems."""
    data = {
        "data": {
            "user": {
                "result": {
                    "timeline_v2": {
                        "timeline": {
                            "instructions": [
                                {
                                    "type": "TimelineAddToModule",
                                    "moduleItems": [
                                        {
                                            "item": {
                                                "itemContent": {
                                                    "tweet_results": {
                                                        "result": {
                                                            "__typename": "Tweet",
                                                            "legacy": {"id_str": "400"},
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    ],
                                }
                            ]
                        }
                    }
                }
            }
        }
    }
    tweets, _ = _parse_timeline(data, ("data", "user", "result"))
    assert len(tweets) == 1
    assert tweets[0]["legacy"]["id_str"] == "400"


def test_cursor_extraction():
    data = _make_data(
        [
            _make_entry("tweet-500", "item", "500"),
            _make_entry("cursor-bottom-123", "cursor", cursor_value="NEXT_CURSOR"),
        ],
        timeline_key="timeline_v2",
    )
    tweets, cursor = _parse_timeline(data, ("data", "user", "result"))
    assert len(tweets) == 1
    assert cursor == "NEXT_CURSOR"


def test_empty_instructions():
    data = _make_data([], timeline_key="timeline_v2")
    tweets, cursor = _parse_timeline(data, ("data", "user", "result"))
    assert tweets == []
    assert cursor is None


def test_unknown_entry_types_ignored():
    data = _make_data(
        [
            {"entryId": "foo", "content": {"entryType": "UnknownEntry"}},
            _make_entry("tweet-600", "item", "600"),
        ],
        timeline_key="timeline_v2",
    )
    tweets, _ = _parse_timeline(data, ("data", "user", "result"))
    assert len(tweets) == 1
    assert tweets[0]["legacy"]["id_str"] == "600"
