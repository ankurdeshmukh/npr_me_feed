import datetime as dt
import sys
import xml.dom.minidom
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_feed as bf  # noqa: E402

DAY = dt.date(2026, 11, 17)
BASE = "https://ondemand.npr.org/anon.npr-mp3/npr"


def item(title, name, seg):
    return (f"<item><title>{title}</title><guid>https://www.npr.org/{name}</guid>"
            f'<enclosure url="{BASE}/me/2026/11/{name}.mp3?seg={seg}&amp;d=240" '
            'length="1000" type="audio/mpeg"/>'
            "<itunes:duration>240</itunes:duration></item>")


SOURCE = ('<rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
          + item("Hurricane season wraps", "20261117_me_hurricane", 10)
          + item("Senate vote &amp; budget", "20261117_me_senate", 2)
          + item("Not Morning Edition", "20261117_atc_other", 1)
          + item("Yesterday", "20261116_me_yesterday", 3)
          + "</channel></rss>")


def test_parse_and_feed():
    days = bf.parse_stories(SOURCE)
    assert list(days) == [DAY - dt.timedelta(days=1), DAY]
    s = days[DAY]
    assert [x["title"] for x in s] == ["Senate vote & budget", "Hurricane season wraps"], s
    assert s[0]["duration"] == 240 and s[0]["length"] == 1000
    # a story that arrives late is still numbered in air order
    state = bf.merge([], DAY, s[1:])
    state = bf.merge(state, DAY, s)
    state = bf.merge(state, DAY, s)  # rerun adds nothing new
    assert [(x["seq"], x["title"]) for x in state] == [
        (2, "Hurricane season wraps"), (1, "Senate vote & budget")]
    rss = bf.build_rss(state, "https://x.github.io/npr-me-feed")
    xml.dom.minidom.parseString(rss)  # well-formed
    assert rss.count("<item>") == 2 and 'length="1000"' in rss
    # only the latest day stays in the feed
    newer = bf.merge(state, DAY + dt.timedelta(days=1), [dict(s[0], audio="new.mp3")])
    assert [x["day"] for x in newer] == ["2026-11-18"]


def test_hostile_input():
    def source(url, duration="1"):
        return ('<rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
                f"<item><title>t</title><enclosure url='{url}' length='1'/>"
                f"<itunes:duration>{duration}</itunes:duration></item></channel></rss>")

    good = f"{BASE}/me/2026/11/20261117_me_x.mp3"
    for url in (good.replace("https:", "http:"),
                good.replace("ondemand.npr.org", "evil.example"),
                good.replace("20261117_me", "20261399_me"),
                "https://[bad/20261117_me_x.mp3"):
        assert bf.parse_stories(source(url)) == {}, url
    assert bf.parse_stories(source(good, "\u00b2"))[DAY][0]["duration"] == 0
    # a quote in a link stays inside its attribute
    days = bf.parse_stories(source(good + '?q=" injected="1'))
    rss = bf.build_rss(bf.merge([], DAY, days[DAY]), "")
    enclosure = xml.dom.minidom.parseString(rss).getElementsByTagName("enclosure")[0]
    assert not enclosure.hasAttribute("injected")
    for url in ("file:///etc/hosts", "http://example.com", "notaurl"):
        try:
            bf.fetch(url)
        except ValueError as e:
            assert url not in str(e)
        else:
            raise AssertionError(url)


if __name__ == "__main__":
    test_parse_and_feed()
    test_hostile_input()
    print("ok")
