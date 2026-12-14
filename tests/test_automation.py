"""Automation fixes: niche self-heal (ensure_niche_brains), automatic rollout, and the PyYAML install in the select jobs."""
import importlib.util
import json
import tempfile
from datetime import date
from pathlib import Path

import yaml

from tests.helpers import ROOT


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ens = _load("ensure_niche_brains")
roll = _load("auto_rollout")
tune = _load("tune_niche_configs")

REG = {"owner": "o", "brain_mode": "separate", "niches": [
    {"id": "a", "enabled": True, "launch_week": 1, "languages": ["en"], "primary_lang": "en", "pages_project": "pa", "brain_repo": "o/ba"},
    {"id": "b", "enabled": True, "launch_week": 2, "languages": ["en"], "primary_lang": "en", "pages_project": "pb", "brain_repo": "o/bb"},
    {"id": "c", "enabled": False, "launch_week": 3, "languages": ["en"], "primary_lang": "en", "pages_project": "pc", "brain_repo": "o/bc"},
]}


SAMPLE_NICHES = """brain_mode: separate
owner: o
niches:
- id: tech-gadgets
  name_en: Tech
  launch_week: 1
  enabled: true
  languages:
  - en
  primary_lang: en
  pages_project: pt
  brain_repo: o/bt
- id: ai-tools-remote-work
  name_en: AI
  launch_week: 2
  enabled: false
  languages:
  - en
  primary_lang: en
  pages_project: pai
  brain_repo: o/bai
- id: jobs-education-bd
  name_en: Jobs
  launch_week: 3
  enabled: false
  languages:
  - en
  primary_lang: en
  pages_project: pj
  brain_repo: o/bj
"""


def test_select_jobs_install_pyyaml_before_importing_it():
    for name in ("hourly-niches.yml", "auto-enable-niches.yml"):
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        steps = wf["jobs"]["select"]["steps"]
        install = next(i for i, s in enumerate(steps) if "pip install pyyaml" in s.get("run", ""))
        user = next(i for i, s in enumerate(steps) if "import" in s.get("run", "") and "yaml" in s.get("run", ""))
        assert install < user, name


def test_hourly_niches_self_heals_before_picking():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "hourly-niches.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["select"]["steps"]
    heal = next(i for i, s in enumerate(steps) if "ensure_niche_brains.py" in s.get("run", ""))
    pick = next(i for i, s in enumerate(steps) if s.get("id") == "pick")
    assert heal < pick and steps[heal]["continue-on-error"] is True


def test_ensure_seeds_only_missing_niches_and_skips_unknown():
    codes = {"o/ba": 200, "o/bb": 404, "o/bc": 404}
    seeded = []

    def http(token, url):
        repo = "/".join(url.split("/repos/")[1].split("/")[:2])
        return codes[repo]

    def seed(argv):
        seeded.append(argv[1])
        codes["o/bb"] = 200                                  # the seed made the file appear
        return 0

    assert ens.ensure(REG, "tok", http, seed) == {"a": "ok", "b": "seeded"}       # c is disabled: never touched
    assert seeded == ["b"]
    seeded.clear()
    codes["o/ba"] = 500                                       # API trouble: do not touch it
    assert ens.ensure(REG, "tok", http, seed)["a"] == "unknown" and seeded == []


def test_ensure_reports_failed_seed_and_continues():
    def http(token, url):
        return 404

    def seed(argv):
        raise RuntimeError("boom")

    res = ens.ensure(REG, "tok", http, seed)
    assert res == {"a": "seed-failed", "b": "seed-failed"}


def test_rollout_steps_and_capacity():
    reg = yaml.safe_load(yaml.safe_dump({**REG, "rollout": {"auto": True, "start_date": "2026-12-08", "days_per_step": 7}}))
    reg["niches"][1]["enabled"] = False
    h = {"a"}
    assert roll.plan(reg, h, date(2026, 12, 8), 5)[0] == []                       # step 1: only a (already on)
    assert roll.plan(reg, h, date(2026, 12, 15), 5)[0] == ["b"]                   # step 2
    assert roll.plan(reg, h, date(2026, 12, 22), 5)[0] == ["b", "c"]              # step 3: catch-up in launch order
    assert roll.plan(reg, h, date(2026, 12, 22), 2)[0] == ["b"]                   # capacity 2 accounts -> only one more
    assert roll.plan(reg, {"a", "b"}, date(2026, 12, 22), 5)[0] == ["c"]          # a niche switched off by hand stays off
    reg["rollout"]["auto"] = False
    assert roll.plan(reg, h, date(2026, 12, 22), 5)[0] == []
    reg["rollout"].update(auto=True, max_niches=1)
    assert roll.plan(reg, h, date(2026, 12, 22), 9)[0] == []                      # explicit max wins over accounts


def test_rollout_edits_only_the_one_enabled_line_and_remembers():
    with tempfile.TemporaryDirectory() as d:
        n, s = Path(d) / "niches.yaml", Path(d) / "state.json"
        n.write_text(SAMPLE_NICHES, encoding="utf-8")                      # fixed sample: the live niches.yaml changes with every dashboard toggle
        (Path(d) / "rollout.yaml").write_text("auto: true\nstart_date: 2026-12-08\ndays_per_step: 7\nniches_per_account: 1\nmax_niches: 0\n", encoding="utf-8")
        before = yaml.safe_load(n.read_text(encoding="utf-8"))
        s.write_text(json.dumps({"handled": ["tech-gadgets"]}), encoding="utf-8")
        due = roll.run(n, s, date(2027, 1, 20), accounts=2)
        assert due == ["ai-tools-remote-work"]                              # capacity 2 accounts: tech + one more
        after = yaml.safe_load(n.read_text(encoding="utf-8"))
        changed = [x["id"] for x, y in zip(before["niches"], after["niches"]) if x != y]
        assert changed == ["ai-tools-remote-work"] and after["niches"][1]["enabled"] is True
        assert "ai-tools-remote-work" in json.loads(s.read_text(encoding="utf-8"))["handled"]
        assert roll.run(n, s, date(2027, 1, 20), accounts=2) == []                 # idempotent
        # user switches it off again: rollout must not turn it back on
        n.write_text(n.read_text(encoding="utf-8").replace(
            "id: ai-tools-remote-work\n  name_en: AI\n  launch_week: 2\n  enabled: true",
            "id: ai-tools-remote-work\n  name_en: AI\n  launch_week: 2\n  enabled: false"), encoding="utf-8")
        again = roll.run(n, s, date(2027, 1, 20), accounts=2)
        assert "ai-tools-remote-work" not in again                                 # stays off; only another due niche may start
        assert yaml.safe_load(n.read_text(encoding="utf-8"))["niches"][1]["enabled"] is False


def test_count_accounts():
    assert roll.count_accounts(None) == 1 and roll.count_accounts("not json") == 1
    assert roll.count_accounts(json.dumps({"A": {"a": "x", "t": "y"}, "B": {"a": "x", "t": "y"}, "C": {"a": "", "t": "y"}})) == 2


def test_shipped_registry_is_valid_and_rollout_state_has_tech():
    from newsbot.niches import validate
    reg = yaml.safe_load((ROOT / "niches.yaml").read_text(encoding="utf-8"))
    assert validate(reg)
    assert yaml.safe_load((ROOT / "rollout.yaml").read_text(encoding="utf-8"))["auto"] is True
    assert "tech-gadgets" in json.loads((ROOT / "rollout-state.json").read_text(encoding="utf-8"))["handled"]


def test_every_workflow_that_runs_setup_check_passes_the_brain_token():
    for name in ("enable-niche.yml", "auto-enable-niches.yml"):
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        step = next(s for j in wf["jobs"].values() for s in j["steps"] if "setup_check.py" in s.get("run", ""))
        assert step["env"]["BRAIN_REPO_TOKEN"] == "${{ secrets.GH_REPO_CREATE_TOKEN }}", name


def test_auto_enable_select_prints_only_the_output_line_to_github_output():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "auto-enable-niches.yml").read_text(encoding="utf-8"))
    run = next(s["run"] for s in wf["jobs"]["select"]["steps"] if s.get("id") == "pick")
    prints = [l.strip() for l in run.splitlines() if l.strip().startswith("print(")]
    assert prints and all("file=sys.stderr" in p for p in prints if "niches=" not in p), prints


def test_pages_project_creation_tolerates_409_and_retries_once():
    sc = _load("setup_check")
    env = {"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "a", "PAGES_PROJECT": "p"}

    def make(post_codes):
        codes = list(post_codes)

        def http(method, url, headers, body=None):
            if "/tokens/verify" in url:
                return 200, {"success": True}
            if method == "GET":
                return 404, {}
            return codes.pop(0), {}
        return http

    res = lambda http: dict((n, s) for s, n in sc.check_cloudflare(env, http, sleep=lambda s: None))
    assert res(make([409]))["pages project created"] == "OK"
    assert res(make([500, 200]))["pages project created"] == "OK"
    assert res(make([500, 500]))["pages project created"] == "FAIL"


OLD_CFG = """# cfg
site:
  name: X
limits:
  max_new_per_day: 24
  min_independent_sources: 3
  min_update_fact_words: 5
scoring:
  threshold: 0.6   # keep
  breadth_norm: 6
clustering:
  embedding_threshold: 0.78
"""


def test_tune_changes_only_old_defaults_once_and_keeps_comments():
    new, ch = tune.tune_text(OLD_CFG)
    cfg = yaml.safe_load(new)
    assert cfg["limits"]["min_independent_sources"] == 2 and cfg["scoring"] == {"threshold": 0.45, "velocity_window_hours": 3, "breadth_norm": 4}
    assert cfg["limits"]["min_update_fact_words"] == 5 and cfg["clustering"]["embedding_threshold"] == 0.78
    assert "# keep" in new and len(ch) == 4
    assert tune.tune_text(new) == (new, [])                                   # marker: never applied twice
    hand = OLD_CFG.replace("min_independent_sources: 3", "min_independent_sources: 4").replace("threshold: 0.6", "threshold: 0.5")
    out, ch2 = tune.tune_text(hand)
    assert yaml.safe_load(out)["limits"]["min_independent_sources"] == 4 and yaml.safe_load(out)["scoring"]["threshold"] == 0.5  # hand edits kept
    assert ch2 == ["breadth_norm 6->4"]
    assert tune.tune_text("limits:\n  min_independent_sources: 2\n") == ("limits:\n  min_independent_sources: 2\n", [])


def test_tune_brain_puts_once_and_skips_when_unreachable():
    import base64
    store = {"text": OLD_CFG, "puts": 0}

    def api(token, method, url, body=None):
        if method == "GET":
            return 200, {"content": base64.b64encode(store["text"].encode()).decode(), "sha": "s1"}
        store["puts"] += 1
        store["text"] = base64.b64decode(body["content"]).decode()
        return 200, {}
    assert tune.tune_brain("o/b", "tok", api) == "tuned" and store["puts"] == 1
    assert tune.tune_brain("o/b", "tok", api) == "ok" and store["puts"] == 1
    assert tune.tune_brain("o/b", "tok", lambda *a, **k: (404, {})) == "skipped"
    assert tune.tune_brain("o/b", "tok", lambda *a, **k: (500, {})) == "skipped"


def test_all_niche_templates_start_tuned_and_parse():
    files = sorted((ROOT / "brain-template" / "niches").glob("*/config/newsbot.yaml"))
    assert len(files) == 12
    for f in files:
        text = f.read_text(encoding="utf-8")
        cfg = yaml.safe_load(text)
        assert tune.MARKER in text and tune.MARKER2 in text and cfg["limits"]["min_independent_sources"] == 2, f
        assert cfg["research"]["min_facts_to_write"] == 6 and cfg["qa"]["max_repair_attempts"] == 0, f
        assert all(v in (220, 250) for v in cfg["qa"]["min_words"].values()), f
        assert cfg["publish"]["on_review"] == "publish" and cfg["publish"]["on_sensitive"] == "reject", f
        assert cfg["write"]["max_tokens"] == 6000 and cfg["write"]["translate_from"] == "en" and "en" in cfg["site"]["languages"], f
        assert cfg["scoring"]["threshold"] == 0.45 and cfg["scoring"]["breadth_norm"] == 4 and cfg["scoring"]["velocity_window_hours"] == 3, f


def test_hourly_niches_tunes_before_picking():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "hourly-niches.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["select"]["steps"]
    i = next(i for i, s in enumerate(steps) if "tune_niche_configs.py" in s.get("run", ""))
    assert i < next(i for i, s in enumerate(steps) if s.get("id") == "pick") and steps[i]["continue-on-error"] is True


def test_feed_failure_log_names_the_reason_without_leaking_a_url():
    from newsbot.netsafe import error_label

    class Odd(Exception):
        pass
    assert error_label(OSError("http_404")) == "OSError:http_404"
    assert error_label(OSError("ConnectTimeout")) == "OSError:ConnectTimeout"
    assert error_label(OSError()) == "OSError" and error_label(Odd("https://secret.example/x?k=1")) == "Odd"
    assert "/" not in error_label(OSError("https://secret.example/x")) and ":" in error_label(OSError("httpssecretexamplex"))
    from newsbot.report import _FEED
    assert _FEED.search("feed failed name=Reuters Business error=OSError:http_403").groups() == ("Reuters Business", "OSError:http_403")


# ---------------- niche writer prompts (SchemaError fix) ----------------

def _template_prompts():
    return ROOT / "brain-template" / "prompts"


def test_every_template_writer_prompt_carries_the_json_output_format():
    from newsbot.niches import WRITER_PROMPTS
    for name in WRITER_PROMPTS:
        text = (_template_prompts() / name).read_text(encoding="utf-8")
        assert "Return ONLY this JSON object" in text and "body_markdown" in text and "HARD RULES" in text, name


def test_compose_keeps_the_json_spec_last_and_drops_unsafe_niche_bullets():
    from newsbot.niches import compose_writer_prompt
    overlay = (ROOT / "brain-template" / "niches" / "tech-gadgets" / "prompts" / "write.md").read_text(encoding="utf-8")
    base = (_template_prompts() / "write_en.md").read_text(encoding="utf-8")
    out = compose_writer_prompt(base, overlay)
    assert out.index("NICHE NOTES") < out.index("Return ONLY this JSON object") and out.endswith(base[base.index("Return ONLY"):])
    assert "No medical diagnosis" in out and "Numbers: only from the fact sheet" in out
    for dropped in ("Evergreen first", "Affiliate rule", "Categories allowed", "QA rules for this niche"):
        assert dropped not in out, dropped
    assert compose_writer_prompt(base, "") == base and compose_writer_prompt("no spec here", overlay).count("NICHE NOTES") == 1


def test_seeder_no_longer_replaces_writer_prompts():
    import importlib.util
    spec = importlib.util.spec_from_file_location("seed_niche_brain", ROOT / "scripts" / "seed_niche_brain.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    reg = yaml.safe_load((ROOT / "niches.yaml").read_text(encoding="utf-8"))
    niche = next(n for n in reg["niches"] if n["id"] == "tech-gadgets")
    with tempfile.TemporaryDirectory() as d:
        mod.seed(niche, Path(d), ROOT / "brain-template", False, "separate")
        for name in ("write_en.md", "write_bn.md", "write_es.md", "write_fr.md", "write_hi.md", "write_default.md"):
            text = (Path(d) / "prompts" / name).read_text(encoding="utf-8")
            assert "body_markdown" in text and "NICHE NOTES" in text and not text.startswith("# Prompts"), name


def test_repair_fixes_broken_prompts_once_and_keeps_hand_edits():
    import base64
    rp = _load("repair_niche_prompts")
    broken = "# Prompts — Tech\n\n## Writer rules for this niche\n- Numbers: only from the fact sheet.\n"
    files = {"config/newsbot.yaml": "x", "prompts/write_en.md": broken, "prompts/write_bn.md": broken,
             "prompts/write_default.md": "<!-- version: 1 -->\nold generic writer body_markdown",
             "prompts/write_hi.md": "<!-- version: 9 -->\nmy own edited prompt body_markdown",
             "prompts/extract.md": "<!-- version: 1 -->\nold", "prompts/verify.md": "<!-- version: 2 -->\nnew enough"}
    puts = []

    def api(token, method, url, body=None):
        path = url.split("/contents/")[1]
        if method == "GET":
            if path not in files:
                return 404, {}
            return 200, {"content": base64.b64encode(files[path].encode()).decode(), "sha": "s"}
        puts.append(path)
        files[path] = base64.b64decode(body["content"]).decode()
        return 200, {}
    c = rp.repair_brain("tech-gadgets", "o/b", "tok", api)
    assert sorted(puts) == ["prompts/extract.md", "prompts/write_bn.md", "prompts/write_default.md", "prompts/write_en.md",
                            "prompts/write_es.md", "prompts/write_fr.md"] and c["failed"] == 0
    assert "body_markdown" in files["prompts/write_en.md"] and "NICHE NOTES" in files["prompts/write_en.md"]
    assert files["prompts/write_hi.md"].startswith("<!-- version: 9 -->")                    # hand edit kept
    puts.clear()
    c2 = rp.repair_brain("tech-gadgets", "o/b", "tok", api)
    assert puts == [] and c2["fixed"] == 0                                                   # second pass changes nothing
    assert rp.repair_brain("x", "o/none", "tok", lambda *a, **k: (404, {}))["skipped"] == 1   # unseeded brain untouched


def test_hourly_niches_repairs_prompts_before_picking():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "hourly-niches.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["select"]["steps"]
    i = next(i for i, s in enumerate(steps) if "repair_niche_prompts.py" in s.get("run", ""))
    assert i < next(i for i, s in enumerate(steps) if s.get("id") == "pick") and steps[i]["continue-on-error"] is True


OLD_FULL = """site:
  name: X
limits:
  min_independent_sources: 3
publish:
  on_failure: reject
  on_sensitive: reject
  on_review: reject
scoring:
  threshold: 0.6
  breadth_norm: 6
research:
  min_facts_to_write: 12
qa:
  min_words:
    bn: 450
    en: 500
    es: 500
    fr: 500
    hi: 500
  max_repair_attempts: 2
  min_confirmed_facts: 1
write:
  own_source_chars: 1500
  local_angle:
    en: Keep this.
sensitive:
  keywords:
    minors:
    - child
"""


def test_tune_v2_publishing_settings_once_and_keep_hand_edits():
    new, ch = tune.tune_text(OLD_FULL)
    cfg = yaml.safe_load(new)
    assert cfg["publish"] == {"on_failure": "reject", "on_sensitive": "reject", "on_review": "publish"}      # sensitive stays strict
    assert cfg["research"]["min_facts_to_write"] == 6 and cfg["qa"]["max_repair_attempts"] == 0 and cfg["qa"]["min_confirmed_facts"] == 1
    assert cfg["qa"]["min_words"]["en"] == 250 and cfg["qa"]["min_words"]["bn"] == 220
    assert cfg["write"] == {"max_tokens": 6000, "translate_from": "en", "own_source_chars": 1500, "local_angle": {"en": "Keep this."}}
    assert cfg["sensitive"]["keywords"]["minors"] == ["child"] and tune.tune_text(new) == (new, [])
    hand = OLD_FULL.replace("en: 500", "en: 700").replace("min_facts_to_write: 12", "min_facts_to_write: 9")
    out = yaml.safe_load(tune.tune_text(hand)[0])
    assert out["qa"]["min_words"]["en"] == 700 and out["research"]["min_facts_to_write"] == 9              # not the old defaults: kept


# ---------------- daily single-source fallback settings + feed top-up ----------------

top = _load("topup_niche_sources")


def test_tune_v3_fallback_only_for_low_risk_niches_and_only_once():
    on, ch = tune.tune_text(OLD_FULL, "tech-gadgets")
    cfg = yaml.safe_load(on)
    assert cfg["limits"]["single_source_fallback_hours"] == 20 and cfg["limits"]["single_source_threshold"] == 0.3
    assert cfg["limits"]["min_independent_sources"] == 2 and "single_source_fallback_hours ->20" in ch
    assert tune.tune_text(on, "tech-gadgets") == (on, [])                                   # marker: once
    off = yaml.safe_load(tune.tune_text(OLD_FULL, "finance-money")[0])
    assert "single_source_fallback_hours" not in off["limits"]                              # money/health/visa/jobs/sports: never
    for risky in ("finance-money", "health-fitness-wellness", "jobs-education-bd", "travel-visa", "sports-entertainment"):
        assert risky not in tune.FALLBACK_NICHES
    hand = OLD_FULL.replace("limits:\n", "limits:\n  single_source_fallback_hours: 0\n")
    assert yaml.safe_load(tune.tune_text(hand, "tech-gadgets")[0])["limits"]["single_source_fallback_hours"] == 0   # hand choice kept


def test_templates_carry_the_fallback_for_low_risk_niches_only():
    for f in sorted((ROOT / "brain-template" / "niches").glob("*/config/newsbot.yaml")):
        cfg = yaml.safe_load(f.read_text(encoding="utf-8"))
        nid = f.parent.parent.name
        has = cfg["limits"].get("single_source_fallback_hours")
        assert (has == 20) == (nid in tune.FALLBACK_NICHES), nid
        assert cfg["limits"]["min_independent_sources"] == 2, nid                           # the normal rule is untouched


SRC = "# sources\nfeeds:\n- name: A\n  url: https://a.example/feed\n  tier: 2\n  lang: en\n  kind: rss\n"
EXTRA = [{"name": "A again", "url": "https://a.example/feed"}, {"name": "B", "url": "https://b.example/rss"}]


def test_topup_adds_missing_feeds_once_and_never_duplicates_or_resurrects():
    new, n = top.append_feeds(SRC, EXTRA)
    feeds = yaml.safe_load(new)["feeds"]
    assert n == 1 and [f["url"] for f in feeds] == ["https://a.example/feed", "https://b.example/rss"] and feeds[1]["tier"] == 2
    assert top.MARKER in new and top.append_feeds(new, EXTRA) == (new, 0)                   # marker: once, a removed feed stays removed
    assert top.append_feeds(SRC + "extra_key: 1\n", EXTRA) == (SRC + "extra_key: 1\n", 0)   # not a plain feeds file: untouched
    assert top.append_feeds("feeds: [", EXTRA) == ("feeds: [", 0)                          # unparsable: untouched
    assert top.append_feeds(SRC, [EXTRA[0]]) == (SRC, 0)


def test_topup_brain_puts_once():
    import base64
    store = {"text": SRC, "puts": 0}

    def api(token, method, url, body=None):
        if method == "GET":
            return 200, {"content": base64.b64encode(store["text"].encode()).decode(), "sha": "s"}
        store["puts"] += 1
        store["text"] = base64.b64decode(body["content"]).decode()
        return 200, {}
    assert top.topup_brain("o/b", EXTRA, "tok", api) == "added=1" and store["puts"] == 1
    assert top.topup_brain("o/b", EXTRA, "tok", api) == "ok" and store["puts"] == 1
    assert top.topup_brain("o/b", EXTRA, "tok", lambda *a, **k: (404, {})) == "skipped"


def test_extra_feed_file_is_valid_and_matches_real_niches():
    extras = top.load_extras()
    ids = {n["id"] for n in yaml.safe_load((ROOT / "niches.yaml").read_text(encoding="utf-8"))["niches"]}
    assert extras and set(extras) <= ids
    for nid, feeds in extras.items():
        urls = [f["url"] for f in feeds]
        assert len(urls) == len(set(urls)) and all(u.startswith("https://") and f["name"] for f, u in zip(feeds, urls)), nid


def test_hourly_niches_tops_up_feeds_before_picking():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "hourly-niches.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["select"]["steps"]
    i = next(i for i, s in enumerate(steps) if "topup_niche_sources.py" in s.get("run", ""))
    assert i < next(i for i, s in enumerate(steps) if s.get("id") == "pick") and steps[i]["continue-on-error"] is True
