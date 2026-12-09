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
        assert text.startswith(tune.MARKER) and cfg["limits"]["min_independent_sources"] == 2, f
        assert cfg["scoring"]["threshold"] == 0.45 and cfg["scoring"]["breadth_norm"] == 4 and cfg["scoring"]["velocity_window_hours"] == 3, f


def test_hourly_niches_tunes_before_picking():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "hourly-niches.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["select"]["steps"]
    i = next(i for i, s in enumerate(steps) if "tune_niche_configs.py" in s.get("run", ""))
    assert i < next(i for i, s in enumerate(steps) if s.get("id") == "pick") and steps[i]["continue-on-error"] is True
