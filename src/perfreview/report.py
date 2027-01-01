"""Turn results/summary.json into self-contained pages: the data report and a companion on how it
was built, each in English and French."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from .common import ROOT

HERE = ROOT / "src" / "perfreview"
DOCS = ROOT / "docs"
REPO = "https://github.com/robertroutledge/canada-soccer-performance-review"
FONTS = {"sans-400": "public-sans-latin-400-normal", "sans-700": "public-sans-latin-700-normal",
         "head-800": "sofia-sans-extra-condensed-latin-800-normal"}
MONTHS_FR = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
STATSBOMB_ONLY = ("shots_in_box", "np_xg", "set_piece_xg", "progressive_passes", "progressive_carries", "box_entries",
                  "crosses", "final_third_passes", "pressures", "high_pressures", "counterpressures", "high_regains", "ppda")
DIGITS = {"possession": dict(digits=0, pct=True), "pass_rate": dict(digits=0, pct=True),
          "field_tilt": dict(digits=0, pct=True), "conversion": dict(digits=2), "ppda": dict(digits=1),
          **{k: dict(digits=1) for k in ("xg", "np_xg", "set_piece_xg", "distance_km", "high_speed_km", "sprint_km")}}


def claims(r: dict) -> dict[str, bool]:
    """What the written text says, as tests. New data that breaks one stops the build."""
    o, records = r["overlap"], r["records"]
    sb = [m for m in records if m["counts_from"] == "StatsBomb"]
    physical = [m for m in records if m["team"]["distance_km"] is not None]
    return {
        "there is one record per match": len({(m["date"], m["gender"]) for m in records}) == len(records),
        "both teams are covered": {m["gender"] for m in records} == {"male", "female"},
        "physical data exists for World Cups only": all(m["tournament"] == "World Cup" for m in physical)
        and len(physical) < len(records),
        "StatsBomb and FIFA agree on every score": o["goals"] == 0,
        "FIFA counts fewer passes every time": o["lower_passes"] == o["team_rows"],
        "FIFA counts more crosses every time": o["higher_crosses"] == o["team_rows"],
        "passes differ by up to about 20%": 0.15 < o["passes_share"] <= 0.205,
        "FIFA gives xG from 2026 only": all(
            m["team"]["xg"] is not None and m["year"] >= 2026 for m in records if m["counts_from"] == "FIFA"),
        "every StatsBomb match has every StatsBomb measure": all(
            m[side][k] is not None for m in sb for side in ("team", "other") for k in STATSBOMB_ONLY),
        "no FIFA match has a StatsBomb-only measure": all(
            m["team"][k] is None for m in records if m["counts_from"] == "FIFA" for k in STATSBOMB_ONLY),
        "six club leagues": r["club_leagues"] == 6,
        "only one warning among the checks": [q["check_name"] for q in r["quality"] if not q["passed"]]
        == ["fifa_and_statsbomb_agree_on_passes"],
    }


def formatters(lang: str) -> dict:
    fr = lang == "fr"

    def n(value, digits=1):
        text = f"{value:,.{digits}f}"
        return text.replace(",", "\u202f").replace(".", ",") if fr else text

    def pct(value):
        return f"{100 * value:.0f}" + ("\u00a0%" if fr else "%")

    return dict(n=n, pct=pct)


def page_data(r: dict, c: dict, n, lang: str) -> dict:
    """The match records with names, dates and tournaments in the page's language."""
    def day(iso):
        d = dt.date.fromisoformat(iso)
        if lang == "fr":
            return f"{d.day}{'er' if d.day == 1 else ''} {MONTHS_FR[d.month - 1]} {d.year}"
        return f"{d:%B} {d.day}, {d.year}"

    def country(name):
        if lang == "fr" and name not in c["countries"]:
            raise RuntimeError(f"No French name for {name}")
        return c["countries"].get(name, name)
    matches = [dict(
        id=i, g=m["gender"], day=day(m["date"]), t=f"{c['tournaments'][m['tournament']]} {m['year']}"
        if lang == "fr" else f"{m['year']} {c['tournaments'][m['tournament']]}",
        o=country(m["opponent"]), s=[m["goals"], m["goals_against"]],
        src=m["counts_from"], a=m["team"], b=m["other"]) for i, m in enumerate(r["records"])]
    measures = [dict(k=m["k"], n=m["n"], g=m["g"], d=m["d"], core=bool(m["core"]), both="FIFA" in m["s"] and m["s"] != "FIFA",
                     **DIGITS.get(m["k"], dict(digits=0))) for m in c["measures"]]
    return dict(matches=matches,
                payload=dict(lang=lang, locale=f"{lang}-CA", team=c["team"], text=c["ui"] | dict(
                    opponents=c["opponents"], all_tournaments=c["all_tournaments"]),
                    groups=c["groups"], measures=measures, matches=matches))


def expand(value, env: Environment, context: dict):
    """Fill the numbers into every string of the content file."""
    if isinstance(value, dict):
        return {k: expand(v, env, context) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, env, context) for v in value]
    if isinstance(value, str):
        value = env.from_string(value).render(context) if "{{" in value else value
        return value if value.startswith("http") else re.sub(r"(?<=\w)'(?=\w)|(?<=s)'(?= )", "\u2019", value)
    return value


def french_spacing(html: str) -> str:
    """Keep French punctuation on the same line as the word before it."""
    return re.sub(r"(?<=[\w%)»]) (?=[?!:;»])", "\u00a0", html)


def data_uri(path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def build(r: dict) -> list:
    broken = [name for name, holds in claims(r).items() if not holds]
    if broken:
        raise RuntimeError("The data no longer supports this text, so it needs rewriting: " + "; ".join(broken))
    text_env = Environment(undefined=StrictUndefined, autoescape=False)
    page_env = Environment(loader=FileSystemLoader(HERE / "templates"), undefined=StrictUndefined,
                           autoescape=select_autoescape(default=True, default_for_string=True),
                           trim_blocks=True, lstrip_blocks=True)
    records = r["records"]
    loaded = dt.date.fromisoformat(r["run"]["finished_at"][:10])
    statsbomb = sum(m["counts_from"] == "StatsBomb" for m in records)
    base = dict(
        r=r, overlap=r["overlap"],
        cover=dict(matches=len(records), statsbomb=statsbomb, fifa_only=len(records) - statsbomb,
                   physical=sum(m["team"]["distance_km"] is not None for m in records),
                   results=r["results"]["matches"], since=r["results"]["since"]),
        checks=dict(passed=sum(q["passed"] for q in r["quality"]), total=len(r["quality"])))
    script = (HERE / "templates" / "page.js").read_text().strip()
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    DOCS.mkdir(exist_ok=True)
    paths = []
    pages = [(lang, name, template) for name, template in (("", "report"), ("build.", "build")) for lang in ("en", "fr")]
    for lang, name, template in pages:
        content = yaml.safe_load((HERE / "content" / f"{name}{lang}.yaml").read_text())
        context = base | formatters(lang) | dict(
            loaded=f"{loaded.day}{'er' if loaded.day == 1 else ''} {MONTHS_FR[loaded.month - 1]} {loaded.year}" if lang == "fr"
            else f"{loaded:%B} {loaded.day}, {loaded.year}")
        c = expand(content, text_env, context)
        page = page_data(r, c, context["n"], lang) if template == "report" else None
        payload = json.dumps(page["payload"], ensure_ascii=False, separators=(",", ":")) if page else ""
        html = page_env.get_template(f"{template}.html.j2").render(
            context | dict(c=c, page=page, repo=REPO, payload=Markup(payload.replace("<", "\\u003c")), script=Markup(script), script_hash=digest,
                           css=Markup((HERE / "templates" / "page.css").read_text()),
                           fonts={k: data_uri(ROOT / "assets" / "fonts" / f"{v}.woff2", "font/woff2")
                                  for k, v in FONTS.items()},
                           logo=data_uri(ROOT / "assets" / "statsbomb-logo.png", "image/png")))
        if lang == "fr":
            head, rest = html.split("<body", 1)
            text, *code = re.split(r"(?=<script)", rest)
            html = head + "<body" + french_spacing(text) + "".join(code)
        path = DOCS / c["file"]
        path.write_text(html)
        paths.append(path.relative_to(ROOT))
    (DOCS / ".nojekyll").touch()
    return paths
