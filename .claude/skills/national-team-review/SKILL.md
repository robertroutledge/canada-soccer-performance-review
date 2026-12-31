---
name: national-team-review
description: Repeat or update the national team performance review (StatsBomb, FIFA reports, club data) for Canada, another team or a new tournament.
---

# National team performance review

Repo: https://github.com/robertroutledge/canada-soccer-performance-review. Code does every calculation. Your job is to
configure, run, check and write. Never type a statistic from memory or adjust one by hand.

## 1. Agree the review
Confirm the team, the tournaments and the question. If the user has already said, start.

## 2. Get the code and see what data exists
- Clone the repo if it is not already here. Install `requirements-dev.txt` and poppler (`pdftotext`). Set `PYTHONPATH=src`.
- List the available competitions in StatsBomb's `competitions.json` and count the team's matches.
- Find FIFA match reports on fifatrainingcentre.com for World Cups. Other tournaments usually have none.
- Tell the user early if there are fewer than 5 matches or 50 shots. The result would be too uncertain to publish.

## 3. Configure
- Same team, new tournament: edit `config/canada.yaml`. Different team: copy it to a new file and change `team`,
  `fifa_reports`, `later_check` and `club_finishing.nationality`.
- Keep the benchmark list broad. Add new tournaments to it, and do not remove old ones.

## 4. Run
`python -m perfreview load --config <name>`, then `analyse`. For Canada, `python -m perfreview run` does everything.
- A failed blocking check means stop, find the cause and tell the user. Never loosen a limit to make it pass.
- FIFA changes its PDF layout between tournaments. If a report does not parse, fix `extract/fifa.py` and add a test with
  invented data.

## 5. Read the results before writing
Open `results/summary.json` and answer in this order:
1. Did goals differ from xG by more than luck would explain (`p_goals_or_fewer`)?
2. Was the gap before the keeper or at the keeper (`share_before_keeper`)?
3. Was chance quality normal (`profiles`)?
4. Do the players finish normally at their clubs (`club`)?
5. Does later data agree (`fifa`)?
If the honest answer is "no clear pattern", write that.

## 6. Write
- Edit `content/en.yaml`, then `content/fr.yaml` to match. Keep build notes out of the review: they belong in
  `content/build.en.yaml` and `content/build.fr.yaml`. Take numbers from the summary with `{{ }}`.
- Update `claims()` in `report.py` so every statement in the text has a test.
- Lead with the finding, in plain words, and say how uncertain it is. Describe what happened. Do not recommend what coaches
  should work on: that is their decision, not the analyst's.
- Describe team patterns. Do not name, rank or blame players or staff.
- Keep the AI disclosure, the StatsBomb logo, the "not affiliated" line and the limits section.

## 7. Check
- Run `python -m pytest`. Recalculate three headline numbers separately from the raw data.
- Look at all the pages at desktop and phone width.
- Ask the user to have a fluent French speaker read the French page.

## 8. Hand over
Show the user the page. Do not push, publish or create Azure resources until they say yes.
Never commit `data/`, PDFs, shot-level data, player names or credentials.
