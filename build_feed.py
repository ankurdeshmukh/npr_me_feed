#!/usr/bin/env python3
"""Build a personal podcast feed of the latest NPR Morning Edition stories.

Each story becomes one episode whose audio streams straight from NPR's own
servers (nothing is re-hosted). Episodes are dated so that, within a day, they
play in broadcast order. The feed holds only the most recent day available.
Safe to run several times a morning: new stories are added and existing ones
are kept.

The stories come from an NPR podcast feed, whose URL (it includes an API key)
is read from the SOURCE_FEED_URL environment variable.

Usage: python build_feed.py [--date YYYY-MM-DD] [--out docs]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as XML
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
FEED_TITLE = os.environ.get("FEED_TITLE", "My Morning Edition")
SITE_URL = os.environ.get("SITE_URL", "")  # e.g. https://you.github.io/npr-me-feed
AUDIO_HOST = "ondemand.npr.org"


def _is_https(url: str) -> bool:
    return urllib.parse.urlsplit(url).scheme == "https"


def fetch(url: str) -> bytes:
    # The URL holds an API key, so it is never put in an error message.
    if not _is_https(url):
        raise ValueError("the source URL must start with https://")
    req = urllib.request.Request(url, headers={"User-Agent": "npr-me-feed"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if not _is_https(r.geturl()):
            raise ValueError("the source redirected away from https")
        return r.read()


# ---------------------------------------------------------------- parsing
# Morning Edition audio is named like .../20261218_me_some_story.mp3
ME_AUDIO_RE = re.compile(r"/(\d{8})_me_[^/]*\.mp3$")
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def _key(u: str) -> str:
    """Identity of an audio file, ignoring tracking query strings."""
    return u.split("?")[0].lower()


def _int(s: str | None) -> int:
    return int(s) if s and s.isdecimal() else 0


def _parse_item(item: XML.Element) -> tuple[dt.date, dict] | None:
    """Return (broadcast day, story), or None if this isn't a usable ME story."""
    enclosure = item.find("enclosure")
    if enclosure is None:
        return None
    url = enclosure.get("url", "")
    parts = urllib.parse.urlsplit(url)
    # Only pass on audio that really comes from NPR, over https.
    if parts.scheme != "https" or parts.netloc.lower() != AUDIO_HOST:
        return None
    m = ME_AUDIO_RE.search(_key(url))
    if not m:
        return None
    # The day comes from the file name; pubDate can be a day or more off.
    day = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    query = urllib.parse.parse_qs(parts.query)
    guid = (item.findtext("guid") or "").strip()
    return day, {
        "title": (item.findtext("title") or "").strip(),
        "audio": url,
        "story_url": guid if guid.startswith("https://") else "",
        "duration": _int(item.findtext(f"{ITUNES}duration")),
        "length": _int(enclosure.get("length")),
        # position within the broadcast
        "segment": _int(query.get("seg", [""])[0]),
    }


def parse_stories(source: bytes | str) -> dict[dt.date, list[dict]]:
    """Return Morning Edition stories by broadcast day, each day in air order."""
    days: dict[dt.date, dict[str, dict]] = {}
    for item in XML.fromstring(source).iter("item"):
        try:
            parsed = _parse_item(item)
        except ValueError as e:  # one bad item must not stop the feed
            print(f"Skipped a malformed item: {type(e).__name__}", file=sys.stderr)
            continue
        if parsed:
            day, story = parsed
            days.setdefault(day, {})[_key(story["audio"])] = story
    return {day: sorted(found.values(), key=lambda s: s["segment"])
            for day, found in sorted(days.items())}


# ---------------------------------------------------------------- feed
def build_rss(items: list[dict], site: str) -> str:
    now = format_datetime(dt.datetime.now(dt.timezone.utc))
    art = f"{site}/cover.png" if site else ""
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">',
        "<channel>",
        f"<title>{escape(FEED_TITLE)}</title>",
        f"<link>{escape(site or 'https://www.npr.org/programs/morning-edition/')}</link>",
        "<description>Personal feed of the latest NPR Morning Edition stories, "
        "linked to NPR's own audio.</description>",
        "<language>en-us</language>",
        f"<lastBuildDate>{now}</lastBuildDate>",
        "<itunes:block>Yes</itunes:block>",
    ]
    if art:
        parts.append(f"<itunes:image href={quoteattr(art)}/>")
    for it in items:
        pub = format_datetime(dt.datetime.fromisoformat(it["pub"]))
        desc = it.get("story_url") or ""
        parts += [
            "<item>",
            f"<title>{escape(it['episode_title'])}</title>",
            f'<guid isPermaLink="false">{escape(it["guid"])}</guid>',
            f"<pubDate>{pub}</pubDate>",
            f'<enclosure url={quoteattr(it["audio"])} length="{it.get('length', 0)}" type="audio/mpeg"/>',
            f"<description>{escape(desc)}</description>",
        ]
        if it.get("story_url"):
            parts.append(f"<link>{escape(it['story_url'])}</link>")
        if it.get("duration"):
            parts.append(f"<itunes:duration>{it['duration']}</itunes:duration>")
        parts.append("</item>")
    parts += ["</channel>", "</rss>", ""]
    return "\n".join(parts)


def merge(state: list[dict], day: dt.date, stories: list[dict]) -> list[dict]:
    known = {s["guid"] for s in state}
    for s in stories:
        guid = _key(s["audio"])
        if guid in known:
            continue
        state.append({
            "guid": guid, "day": day.isoformat(), "title": s["title"],
            "audio": s["audio"], "story_url": s["story_url"],
            "duration": s["duration"], "length": s["length"],
            "segment": s["segment"],
        })
        known.add(guid)
    # Renumber the day, so a story that shows up late still lands in air order.
    base = dt.datetime.combine(day, dt.time(5, 0), tzinfo=ET)
    todays = sorted((s for s in state if s["day"] == day.isoformat()),
                    key=lambda s: s["segment"])
    for n, s in enumerate(todays, 1):
        s["seq"] = n
        s["episode_title"] = f"{day.strftime('%a %b')} {day.day} · {n:02d} · {s['title']}"
        # one minute apart, in broadcast order
        s["pub"] = (base + dt.timedelta(minutes=n)).isoformat()
    state = todays.copy()  # other days drop off
    state.sort(key=lambda s: s["pub"], reverse=True)  # newest first, as feeds expect
    return state


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD (default: latest day in the source)")
    ap.add_argument("--out", default="docs")
    a = ap.parse_args()
    source_url = os.environ.get("SOURCE_FEED_URL", "")
    if not source_url:
        print("Set SOURCE_FEED_URL to the NPR podcast feed URL.", file=sys.stderr)
        return 1
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else []

    try:
        source = fetch(source_url)
    except Exception as e:  # messages from urllib can repeat the URL and its key
        status = f" {e.code}" if isinstance(e, urllib.error.HTTPError) else ""
        print(f"Could not fetch the source feed: {type(e).__name__}{status}. "
              "Check that SOURCE_FEED_URL is a working https:// URL.", file=sys.stderr)
        return 1
    days = parse_stories(source)
    day = dt.date.fromisoformat(a.date) if a.date else max(days, default=None)
    if day not in days:
        print("No Morning Edition stories found in the source feed.", file=sys.stderr)
        return 1

    stories = days[day]
    print(f"{day}: found {len(stories)} Morning Edition stories")
    for s in stories:
        print("  -", s["title"])
    state = merge(state, day, stories)

    state_path.write_text(json.dumps(state, indent=1))
    (out / "feed.xml").write_text(build_rss(state, SITE_URL.rstrip("/")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
