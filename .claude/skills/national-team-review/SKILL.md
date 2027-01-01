---
name: national-team-review
description: Repeat or update the national team performance data page (StatsBomb, FIFA reports, club data) for Canada, another team or a new tournament.
---

# National team performance data

Repo: https://github.com/robertroutledge/canada-soccer-performance-review. Code does every calculation. Your job is to
configure, run, check and present. Never type a statistic from memory or adjust one by hand.

The page organizes and presents data. It does not argue a finding or tell coaches what to do.

## 1. Agree the scope
Confirm the team, the tournaments and who will use the page. If the user has already said, start.

## 2. Get the code and see what data exists
- Clone the repo if it is not already here. Install `requirements-dev.txt`. Set `PYTHONPATH=src`.
- List the available competitions in StatsBomb's `competitions.json` and count the team's matches.
- Find FIFA match reports on fifatrainingcentre.com for World Cups. Other tournaments usually have none.
- Tell the user early which data is missing.

## 3. Configure
- Same team, new tournament: edit `config/canada.yaml`. Different team: copy it to a new file and change `team`, `fifa_reports`
  and `club_finishing.nationality`.

## 4. Run
`python -m perfreview load --config <name>`, then `analyse`. For Canada, `python -m perfreview run` does everything.
- A failed blocking check means stop, find the cause and tell the user. Never loosen a limit to make it pass.
- FIFA changes its PDF layout between tournaments. If a report does not parse, fix `extract/fifa.py` and add a test with
  invented data.

## 5. Check the sources against each other
Read `overlap` in `results/summary.json`. If two providers count something very differently, use one of them and say so on the page.
Check that a provider uses the same definition for men and women. FIFA's speed limits do not match, for example.

## 6. Write
- Edit `content/en.yaml`, then `content/fr.yaml` to match. Build notes belong in `content/build.en.yaml` and `build.fr.yaml`.
- Every measure needs a plain definition and a source. To add one, calculate it in the loader or `sql/views.sql`, add it to
  `MEASURES` in `analysis.py`, then define it in both languages.
- Update `claims()` in `report.py` so every statement in the text has a test.
- Show gaps in the data openly. Do not name, rank or blame players or staff.
- Keep the AI disclosure, the StatsBomb logo and the "not affiliated" line.

## 7. Check
- Run `python -m pytest`. Recount one match separately from the raw data.
- Open every view at desktop and phone width, in both languages.
- Ask the user to have a fluent French speaker read the French pages.

## 8. Hand over
Show the user the page. Do not push, publish or create Azure resources until they say yes.
Never commit `data/`, PDFs, shot-level data, player names or credentials.
