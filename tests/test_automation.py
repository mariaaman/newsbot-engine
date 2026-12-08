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

REG = {"owner": "o", "brain_mode": "separate", "niches": [
    {"id": "a", "enabled": True, "launch_week": 1, "languages": ["en"], "primary_lang": "en", "pages_project": "pa", "brain_repo": "o/ba"},
    {"id": "b", "enabled": True, "launch_week": 2, "languages": ["en"], "primary_lang": "en", "pages_project": "pb", "brain_repo": "o/bb"},
    {"id": "c", "enabled": False, "launch_week": 3, "languages": ["en"], "primary_lang": "en", "pages_project": "pc", "brain_repo": "o/bc"},
]}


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
        n.write_text((ROOT / "niches.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        (Path(d) / "rollout.yaml").write_text((ROOT / "rollout.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        before = yaml.safe_load(n.read_text(encoding="utf-8"))
        s.write_text(json.dumps({"handled": ["tech-gadgets"]}), encoding="utf-8")
        due = roll.run(n, s, date(2027, 1, 20), accounts=2)
        assert due == ["ai-tools-remote-work"]
        after = yaml.safe_load(n.read_text(encoding="utf-8"))
        changed = [x["id"] for x, y in zip(before["niches"], after["niches"]) if x != y]
        assert changed == ["ai-tools-remote-work"] and after["niches"][1]["enabled"] is True
        assert "ai-tools-remote-work" in json.loads(s.read_text(encoding="utf-8"))["handled"]
        assert roll.run(n, s, date(2027, 1, 20), accounts=2) == []                 # idempotent
        # user switches it off again: rollout must not turn it back on
        n.write_text(roll.set_enabled_in_text(n.read_text(encoding="utf-8"), "ai-tools-remote-work").replace(
            "id: ai-tools-remote-work\n  name_en: AI Tools & Remote Work\n  name_bn: এআই টুলস ও রিমোট ওয়ার্ক\n  launch_week: 2\n  enabled: true",
            "id: ai-tools-remote-work\n  name_en: AI Tools & Remote Work\n  name_bn: এআই টুলস ও রিমোট ওয়ার্ক\n  launch_week: 2\n  enabled: false"), encoding="utf-8")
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
