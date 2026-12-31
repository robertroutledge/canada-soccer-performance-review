# Routledge Canada Soccer Application

## Canada performance review

**Canada's men and women both scored about half the goals their chances were worth. Was it finishing, chance quality or luck?**

| | English | Français |
|---|---|---|
| **The performance review** | [Read](https://robertroutledge.github.io/canada-soccer-performance-review/) | [Lire](https://robertroutledge.github.io/canada-soccer-performance-review/fr.html) |
| **How it was built** | [Read](https://robertroutledge.github.io/canada-soccer-performance-review/how-it-was-built.html) | [Lire](https://robertroutledge.github.io/canada-soccer-performance-review/comment-cest-fait.html) |

An independent portfolio project by Robert Routledge. Not affiliated with or endorsed by Canada Soccer, FIFA or any data
provider.

## The answer in brief

Over 16 World Cup and Copa América matches, leaving out penalties:

- **Chance quality was normal**, so that is not the cause.
- **Accuracy was the problem.** 47 of 200 shots hit the target. Other teams would have managed about 63.
- **Finishing skill looks fine.** The same players score at the expected rate for their North American clubs.
- **The men's accuracy recovered** at the 2026 World Cup, which suggests part of it was a bad run. The women's is untested.

The samples are small. The report says what they can and cannot support.

## About the format

With Microsoft Fabric, this would be an interactive report with slicers for tournament, year, men's or women's team, and
opponent. I don't have a Fabric licence available, so the static HTML page, in English and French, is a sample of the content.

## How it works

The pipeline integrates match data, physical performance, club form and results into a single source of data truth, then applies
the same standardized methods to both national teams.

```mermaid
flowchart LR
  A[StatsBomb<br>events] --> T
  B[FIFA match<br>report PDFs] --> T
  C[Club<br>finishing] --> T
  D[International<br>results] --> T
  T[Join sources,<br>drop names] --> Q{Quality<br>checks}
  Q -- fail --> K[Keep last<br>good data]
  Q -- pass --> S[(SQLite or<br>Azure SQL)]
  S --> V[SQL views] --> M[Models and<br>simulation] --> R[Static page<br>EN + FR]
```

| Folder | What is in it |
|---|---|
| [`src/perfreview`](src/perfreview) | Loaders, quality checks, database code, analysis and page builder |
| [`sql/views.sql`](sql/views.sql) | Reporting views that run on both SQLite and Azure SQL |
| [`config/canada.yaml`](config/canada.yaml) | The settings for this review |
| [`infra/azure`](infra/azure) | Script for a free, password-free Azure SQL Database, plus access roles |
| [`results`](results) | Team-level results behind the page |
| [`tests`](tests) | Tests for the loaders, database, privacy rules and written claims |
| [`.claude/skills`](.claude/skills/national-team-review/SKILL.md) | A Claude skill for repeating the review |

## Run it

Needs Python 3.13 and `pdftotext` (`apt install poppler-utils`, `brew install poppler` or `choco install poppler`).

```bash
pip install -r requirements-dev.txt
export PYTHONPATH=src            # PowerShell: $env:PYTHONPATH = "src"
python -m perfreview run         # downloads about 140 MB the first time
python -m pytest
```

**With Azure SQL instead of SQLite.** The SQL is checked for T-SQL syntax, but this path has not yet been run on a live
Azure database. Install the [ODBC Driver 18](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server),
then:

```powershell
az login
./infra/azure/deploy.ps1 -ServerName <a-unique-name> -MyIp <your-public-ip> -WhatIf   # preview, then run without -WhatIf
pip install -r requirements-azure.txt
# set the two environment variables the script prints, then:
python -m perfreview run
```

## Method

1. **Chance value.** Each shot starts with StatsBomb's expected goals (xG). A separate model built here gives a second opinion.
2. **Accuracy.** A logistic model estimates how often other teams hit the target from the same shot, allowing for distance,
   blockers, pressure, shot type and opponent strength.
3. **Value once struck.** For shots on target, a second model uses placement to estimate the chance of a goal.
4. **Luck.** Every shot is replayed 100,000 times to see how often chance alone gives a result this low.
5. **Opponent strength.** Elo ratings are calculated from every senior international, using only earlier matches.

Canada's own shots are never used to train the models. Models are tested on matches they have not seen.

**How sturdy is it?** About 70% of the gap appears before the keeper. Two other model types put it at 65% and 73%.

A **progressive pass** is a completed open-play pass that starts beyond a team's own 40% of the pitch and ends at least 25%
closer to goal.

## Security, privacy and AI

See [GOVERNANCE.md](GOVERNANCE.md). In short: no passwords, no player names, no redistributed provider data, and AI did
much of the typing. AI also did most of the French, for which the author's French is grateful.

## Licence and credits

Code: [MIT](LICENSE). The data belongs to its providers and is not covered by that licence. Fonts: Public Sans and Sofia Sans
Extra Condensed, under the SIL Open Font License.

<img src="assets/statsbomb-logo.png" alt="StatsBomb" width="230">

Match data provided by StatsBomb. Match reports: FIFA Training Centre. Club data: American Soccer Analysis. Results: Mart Jürisoo.
