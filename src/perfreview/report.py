"""Turn results/summary.json into self-contained pages: the review and a companion on how it was
built, each in English and French."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from .analysis import SHOT_MAP
from .common import ROOT

HERE = ROOT / "src" / "perfreview"
DOCS = ROOT / "docs"
REPO = "https://github.com/robertroutledge/canada-soccer-performance-review"
FONTS = {"sans-400": "public-sans-latin-400-normal", "sans-700": "public-sans-latin-700-normal",
         "head-800": "sofia-sans-extra-condensed-latin-800-normal"}
# The part of the goal line that is drawn, in yards: goal is 36-44 wide and 2.67 high.
VIEW_LEFT, VIEW_RIGHT, VIEW_TOP = 29.0, 51.0, 6.0


def claims(r: dict) -> dict[str, bool]:
    """What the written text says, as tests. New data that breaks one stops the build."""
    j, p, f, club = r["journey"], r["profiles"], r["fifa"], r["club"]
    return {
        "Canada scored fewer goals than expected": j["both"]["goals"] < j["both"]["xg"] - 4,
        "most of the gap comes before the keeper": 0.6 <= j["both"]["share_before_keeper"] <= 0.8,
        "both teams hit the target less than expected": all(
            j[g]["on_target"] < j[g]["expected_on_target"] - 5 for g in ("male", "female")),
        "chance quality is close to normal": all(
            abs(p[g]["canada"]["xg_per_shot"] / p[g]["benchmark"]["xg_per_shot"] - 1) < 0.15 for g in p),
        "benchmark chances are worth 0.09 for both": all(
            round(p[g]["benchmark"]["xg_per_shot"], 2) == 0.09 for g in p),
        "women lowest and men third lowest for accuracy": (
            r["accuracy_rank"]["female"]["rank"], r["accuracy_rank"]["male"]["rank"]) == (1, 3),
        "the shooters finish normally for their clubs": all(0.95 < club[g]["shooters_ratio"] < 1.15 for g in club),
        "so do Canadians in general": all(abs(club[g]["nationals_ratio"] - 1) < 0.05 for g in club),
        "men's accuracy recovered in 2026": f["male_2026_without_qatar"]["on_target_rate"]
        > f["male_2022"]["on_target_rate"] + 0.15,
        "goals lagged outside the Qatar match": f["male_2026_without_qatar"]["goals"]
        < f["male_2026_without_qatar"]["xg"] - 1,
        "chance balance fits opponent strength": all(
            abs(a["actual"] - a["expected"]) < 1.5 * a["standard_error"] for a in r["opponent_adjusted"].values()),
        "no penalty was scored": r["penalties"]["scored"] == 0,
        "other model types agree on the split": all(0.55 <= v <= 0.85 for v in r["robustness"].values()),
        "the second xG model agrees with StatsBomb": abs(j["both"]["own_xg"] / j["both"]["xg"] - 1) < 0.05,
        "only one warning among the checks": sum(not q["passed"] for q in r["quality"]) == 1,
    }


def formatters(lang: str) -> dict:
    fr = lang == "fr"

    def n(value, digits=1):
        text = f"{value:,.{digits}f}"
        return text.replace(",", "\u202f").replace(".", ",") if fr else text

    def pct(value):
        return f"{100 * value:.0f}" + ("\u00a0%" if fr else "%")

    def one_in(p):
        # Rounded on purpose: the simulation is not precise to the last digit.
        size = 1 / p
        step = 50 if size >= 100 else 5
        k = int(round(size / step) * step)
        return f"une fois sur {k}" if fr else f"one time in {k}"

    def signed(value, digits=1):
        return ("+" if value > 0 else "\u2212" if value < 0 else "") + n(abs(value), digits)
    return dict(n=n, pct=pct, one_in=one_in, signed=signed)


def shot_dots() -> dict:
    """Goal-mouth positions in percent of the drawn frame, plus counts of what is not drawn."""
    shots = json.loads(SHOT_MAP.read_text())
    out = {"male": [], "female": [], "blocked": 0, "hidden": 0}
    for s in shots:
        if s["outcome"] == "Blocked":
            out["blocked"] += 1
        elif s["end_z"] is None or not VIEW_LEFT < s["end_y"] < VIEW_RIGHT or s["end_z"] > VIEW_TOP:
            out["hidden"] += 1
        else:
            kind = {"Goal": "goal", "Saved": "saved", "Saved to Post": "saved"}.get(s["outcome"], "missed")
            out[s["gender"]].append(dict(
                kind=kind, x=round(100 * (s["end_y"] - VIEW_LEFT) / (VIEW_RIGHT - VIEW_LEFT), 1),
                y=round(100 * (1 - s["end_z"] / VIEW_TOP), 1)))
    for g in ("male", "female"):       # goals drawn last so they stay on top
        out[g].sort(key=lambda d: ("missed", "saved", "goal").index(d["kind"]))
    return out


def swarm(rows: list[dict], low=-14.0, high=14.0) -> list[dict]:
    """Stack dots that would overlap, so every team stays visible."""
    placed: list[tuple[float, int]] = []
    out = []
    for r in sorted(rows, key=lambda r: (-r["is_team"], abs(r["gap_points"]))):
        x = 100 * (r["gap_points"] - low) / (high - low)
        for level in sorted(range(-6, 7), key=abs):
            if all(abs(x - px) >= 2.3 or level != pl for px, pl in placed):
                break
        placed.append((x, level))
        out.append(dict(r, x_pos=round(x, 2), level=level))
    return out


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
    fifa_groups = [v for k, v in r["fifa"].items() if k in ("male_2022", "female_2023", "male_2026")]
    matches = sum(a["matches"] for a in r["opponent_adjusted"].values())
    loaded = dt.date.fromisoformat(r["run"]["finished_at"][:10])
    months = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    dots = shot_dots()
    base = dict(
        r=r, j=r["journey"], p=r["profiles"], f=r["fifa"], club=r["club"], adj=r["opponent_adjusted"],
        vol=r["volume"], rank=r["accuracy_rank"], pens=r["penalties"], models=r["models"], matches=matches,
        matches_total=r["matches_total"], shots_total=r["shots_total"], confirm=round(r["shots_to_confirm"], -1),
        confirm_matches=round(r["shots_to_confirm"] / (r["journey"]["both"]["shots"] / matches)),
        fifa_matches=sum(g["matches"] for g in fifa_groups), ran_faster=sum(g["ran_faster"] for g in fifa_groups),
        checks=dict(passed=sum(q["passed"] for q in r["quality"]), total=len(r["quality"])),
        map=dots, swarm={g: swarm([a for a in r["accuracy"] if a["gender"] == g]) for g in ("male", "female")},
        goal=dict(left=100 * (36 - VIEW_LEFT) / (VIEW_RIGHT - VIEW_LEFT), width=100 * 8 / (VIEW_RIGHT - VIEW_LEFT),
                  height=100 * 2.67 / VIEW_TOP, aspect=(VIEW_RIGHT - VIEW_LEFT) / VIEW_TOP))
    script = (HERE / "templates" / "page.js").read_text().strip()
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    DOCS.mkdir(exist_ok=True)
    paths = []
    pages = [(lang, name, template) for name, template in (("", "report"), ("build.", "build")) for lang in ("en", "fr")]
    for lang, name, template in pages:
        content = yaml.safe_load((HERE / "content" / f"{name}{lang}.yaml").read_text())
        context = base | formatters(lang) | dict(
            loaded=f"{loaded.day} {months[loaded.month - 1]} {loaded.year}" if lang == "fr"
            else f"{loaded:%B} {loaded.day}, {loaded.year}")
        c = expand(content, text_env, context)
        html = page_env.get_template(f"{template}.html.j2").render(
            context | dict(c=c, repo=REPO, script=Markup(script), script_hash=digest,
                           css=Markup((HERE / "templates" / "page.css").read_text()),
                           fonts={k: data_uri(ROOT / "assets" / "fonts" / f"{v}.woff2", "font/woff2")
                                  for k, v in FONTS.items()},
                           logo=data_uri(ROOT / "assets" / "statsbomb-logo.png", "image/png")))
        if lang == "fr":
            head, rest = html.split("<body", 1)
            text, *code = rest.split("<script>")
            html = head + "<body" + french_spacing(text) + "".join("<script>" + part for part in code)
        path = DOCS / c["file"]
        path.write_text(html)
        paths.append(path.relative_to(ROOT))
    (DOCS / ".nojekyll").touch()
    return paths
