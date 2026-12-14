"""Daily single-source fallback: a low-risk niche that published nothing for N hours may write ONE trusted-source story (attributed)."""
from datetime import timedelta

from newsbot.facts import gather_facts
from newsbot.gate import decide, fallback_open, route_for
from newsbot.llm import LLM, MockProvider
from newsbot.models import Cluster, Story
from newsbot.fetch import fixture_article_fetcher
from tests.test_m3 import ART, _s, item as m3_item, scripted_extract, scripted_verify
from tests.test_multilang import NOW, cfg, scored

DAY0 = NOW - timedelta(hours=12)


def story(sid, hours_ago):
    ts = (NOW - timedelta(hours=hours_ago)).isoformat()
    return Story(sid, first_seen=ts, last_updated=ts, versions={"en": {"url": "u", "published_at": ts, "last_updated": ts}})


def run(c, items, known=None):
    return decide(items, known or {}, c, NOW, DAY0, 0)


def test_off_by_default_and_open_only_after_the_quiet_period():
    assert fallback_open({}, cfg(), NOW) is False                                  # not configured: never
    c = cfg(single_source_fallback_hours=20)
    assert fallback_open({}, c, NOW) is True                                        # nothing ever published: open
    assert fallback_open({"a": story("a", 5)}, c, NOW) is False                     # published 5 h ago: closed
    assert fallback_open({"a": story("a", 30), "b": story("b", 8)}, c, NOW) is False
    assert fallback_open({"a": story("a", 30)}, c, NOW) is True
    cancelled = story("c", 1)
    cancelled.versions["en"]["state"] = "cancelled"
    assert fallback_open({"c": cancelled}, c, NOW) is True                          # a cancelled version is not a publication


def test_single_source_story_is_skipped_normally_and_written_in_the_fallback():
    one = scored("st-one", ["theverge.com"], score=0.35)
    assert run(cfg(), [one])[0].reason == "too_few_trusted_sources"
    d = run(cfg(single_source_fallback_hours=20, single_source_threshold=0.3), [one])[0]
    assert d.action == "NEW" and d.reason == "single_source_fallback" and d.route == ["bn", "en"]
    # the fallback needs a quiet niche
    assert run(cfg(single_source_fallback_hours=20), [one], {"a": story("a", 2)})[0].reason == "too_few_trusted_sources"


def test_fallback_keeps_its_own_score_floor_and_ignores_untrusted_stories():
    c = cfg(single_source_fallback_hours=20, single_source_threshold=0.3)
    assert run(c, [scored("st-low", ["theverge.com"], score=0.2)])[0].reason == "below_threshold"
    nobody = scored("st-none", [], score=0.9)
    assert run(c, [nobody])[0].reason == "too_few_trusted_sources"                   # tier-3 only: never


def test_only_one_fallback_story_per_run_and_normal_stories_are_unaffected():
    c = cfg(single_source_fallback_hours=20, max_new_per_run=5)
    a, b = scored("st-a", ["theverge.com"], 0.5), scored("st-b", ["wired.com"], 0.4)
    ok = scored("st-ok", ["bbc.com", "theverge.com"], 0.3)                           # below normal threshold 0.4: skipped as before
    res = {d.story_id: d for d in run(c, [a, b, ok])}
    assert res["st-a"].reason == "single_source_fallback" and res["st-b"].reason == "too_few_trusted_sources"
    assert res["st-ok"].reason == "below_threshold"
    two = scored("st-two", ["bbc.com", "theverge.com"], 0.9)
    assert run(c, [two])[0].reason == "trending_and_verified_breadth"                # a normal story never uses the fallback label


def test_route_for_relaxed_needs_one_organisation():
    s = scored("st-r", ["theverge.com"])
    assert route_for(s, cfg()) == [] and route_for(s, cfg(), relaxed=True) == ["bn", "en"]


def test_facts_accept_one_organisation_only_when_asked():
    cl = Cluster("st-y", [m3_item("https://www.bbc.com/news/world-asia-1", "bbc.com", 1, "en", "BBC News")])
    from tests.helpers import make_cfg
    llm = LLM(_s(), {"mock": MockProvider({"extract": scripted_extract, "verify": scripted_verify})})
    fetcher = fixture_article_fetcher(ART)
    assert gather_facts(cl, make_cfg(), None, llm, fetcher) == (None, "insufficient_sources")
    fs, status = gather_facts(cl, make_cfg(), None, llm, fetcher, min_sources=1)
    assert status == "ok" and fs is not None and all(f.status != "confirmed" for f in fs.facts)   # one organisation never "confirms"
