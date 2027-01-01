"""Guards on what the public sees: claims, privacy, licences and page security."""
import gzip
import json
import re
import subprocess

import pytest
import yaml

from perfreview import quality, report
from perfreview.common import ROOT

SUMMARY = ROOT / "results" / "summary.json"
PAGES = [ROOT / "docs" / f for f in ("index.html", "fr.html", "how-it-was-built.html", "comment-cest-fait.html")]


@pytest.fixture(scope="module")
def summary():
    return json.loads(SUMMARY.read_text())


def test_every_written_claim_holds(summary):
    broken = [name for name, holds in report.claims(summary).items() if not holds]
    assert not broken


def test_a_false_claim_stops_the_build(summary):
    changed = json.loads(json.dumps(summary))
    changed["overlap"]["goals"] = 1
    with pytest.raises(RuntimeError, match="agree on every score"):
        report.build(changed)


def test_record_matches_the_raw_events(summary):
    """Recount two matches from the provider's files with separate code. Skipped where they are not downloaded."""
    files = {"Uruguay": "2024-07-14", "Cameroon": "2019-06-10"}
    folder = ROOT / "data" / "cache" / "statsbomb"
    if not folder.exists():
        pytest.skip("needs the downloaded source files")
    for opponent, date in files.items():
        record = next(m for m in summary["records"] if m["date"] == date)
        info = next(m for f in folder.glob("matches_*.json") for m in json.loads(f.read_text())
                    if m["match_date"] == date and "Canada" in m["home_team"]["home_team_name"] + m["away_team"]["away_team_name"])
        events = json.loads(gzip.decompress((folder / f"{info['match_id']}.json.gz").read_bytes()))
        for side, ours in (("team", True), ("other", False)):
            e = [x for x in events if ("Canada" in x["team"]["name"]) == ours and x["period"] < 5]
            shots = [x for x in e if x["type"]["name"] == "Shot"]
            passes = [x for x in e if x["type"]["name"] == "Pass"]
            got = record[side]
            assert got["shots"] == len(shots)
            assert got["xg"] == pytest.approx(sum(x["shot"]["statsbomb_xg"] for x in shots), abs=1e-3)
            assert got["np_xg"] == pytest.approx(sum(
                x["shot"]["statsbomb_xg"] for x in shots if x["shot"]["type"]["name"] != "Penalty"), abs=1e-3)
            assert got["shots_in_box"] == sum(x["location"][0] >= 102 and 18 <= x["location"][1] <= 62 for x in shots)
            assert got["passes"] == len(passes)
            assert got["final_third_passes"] == sum(x["location"][0] >= 80 for x in passes)
            assert got["counterpressures"] == sum(x["type"]["name"] == "Pressure" and x.get("counterpress", False) for x in e)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_page_is_self_contained_and_locked_down(page):
    html = page.read_text()
    assert "default-src 'none'" in html and 'content="no-referrer"' in html
    assert not re.search(r'(src|href)="(?!https://|data:|index\.html|fr\.html|how-it-was-built\.html|comment-cest-fait\.html)', html)
    assert not re.search(r'<(script|img|iframe|link)[^>]+(src)="http', html), "no outside requests"
    assert "Claude" in html and 'alt="StatsBomb"' in html
    assert 'Fabric' in html
    assert "Français" in html and "English" in html
    assert "{{" not in html and "nan" not in re.findall(r">([^<]*)<", html)


@pytest.mark.parametrize("name", ["", "build."])
def test_both_languages_have_the_same_content(name):
    en, fr = (yaml.safe_load((ROOT / "src/perfreview/content" / f"{name}{x}.yaml").read_text()) for x in ("en", "fr"))

    def shape(v):
        if isinstance(v, dict):
            return {k: shape(x) for k, x in v.items()}
        return [shape(x) for x in v] if isinstance(v, list) else None
    # English needs no country names translated. Everything else must match.
    assert shape(en | {"countries": None}) == shape(fr | {"countries": None})


def test_every_measure_is_defined_and_available(summary):
    for lang in ("en", "fr"):
        content = yaml.safe_load((ROOT / "src/perfreview/content" / f"{lang}.yaml").read_text())
        worked_out = {"possession", "pass_rate", "field_tilt", "conversion"}
        names = {m["k"] for m in content["measures"]}
        assert len(content["measures"]) == 24, "the companion page gives this number"
        assert names - worked_out <= set(summary["records"][0]["team"])
        assert all(len(m["d"]) > 20 and m["g"] in content["groups"] for m in content["measures"])


def test_every_code_link_leads_somewhere():
    for lang in ("en", "fr"):
        content = yaml.safe_load((ROOT / "src/perfreview/content" / f"build.{lang}.yaml").read_text())
        links = [e["u"] for key, value in content.items() if key.endswith("_links") for e in value]
        assert links and all((ROOT / link).exists() for link in links)


def test_no_text_was_cut_off_by_a_comma():
    """An unquoted comma in {short: form} silently drops the rest of a sentence."""
    def empty(v):
        if isinstance(v, dict):
            return any(x is None or empty(x) for x in v.values())
        return any(map(empty, v)) if isinstance(v, list) else False
    for path in (ROOT / "src/perfreview/content").glob("*.yaml"):
        assert not empty(yaml.safe_load(path.read_text())), path.name


def test_no_shot_level_or_player_data_is_published(summary):
    def keys(v):
        if isinstance(v, dict):
            return set(v) | set().union(*map(keys, v.values()), set())
        return set().union(*map(keys, v), set()) if isinstance(v, list) else set()
    assert not keys(summary) & {"shot_map", "player_id", "event_id", "x", "y", "end_y", "end_z"} | (
        keys(summary) & quality.PERSONAL)
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    assert not [f for f in tracked if f.startswith("data/") or f.endswith((".pdf", ".db", ".env"))]


def test_no_secrets_in_the_repo():
    pattern = re.compile(r"(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,}|AccountKey=|-----BEGIN [A-Z ]*PRIVATE KEY|"
                         r"(password|pwd|secret)\s*[=:]\s*['\"][^'\"]{6,})", re.I)
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".yml", ".yaml", ".md", ".sql", ".ps1", ".json", ".txt"} \
                and "data" not in path.relative_to(ROOT).parts[:1] and path.name != "test_published.py":
            assert not pattern.search(path.read_text(errors="ignore")), path
