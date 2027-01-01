# Routledge Canada Soccer Application

## Canada's performance data in one place

**Match data and physical performance from public sources, organized into one record per match for the men's and women's
national teams.**

| | English | Français |
|---|---|---|
| **The data** | [Open](https://robertroutledge.github.io/canada-soccer-performance-review/) | [Ouvrir](https://robertroutledge.github.io/canada-soccer-performance-review/fr.html) |
| **How it was built** | [Read](https://robertroutledge.github.io/canada-soccer-performance-review/how-it-was-built.html) | [Lire](https://robertroutledge.github.io/canada-soccer-performance-review/comment-cest-fait.html) |

An independent portfolio project by Robert Routledge. Not affiliated with or endorsed by Canada Soccer, FIFA or any data
provider.

## What you can do with it

- **Summary:** averages for Canada and its opponents, for one tournament or all of them.
- **Match by match:** one measure across every match.
- **One match:** every measure for one game, side by side.

The page presents the data and leaves the conclusions to coaches and staff. It also shows what is connected and
what each measure means. Club and results data are in the database: results check every score, and club totals are not shown.

## About the format

With Microsoft Fabric, this would be a live report with slicers for tournament, year, men's or women's team, and opponent, a
scheduled refresh and access by role. I don't have a Fabric licence available, so the HTML page is a sample with basic filters.

## How it works

The pipeline integrates match data, physical performance, club performance and results into a single source of data truth, with
the same measures and checks for both national teams.

```mermaid
flowchart LR
  A[StatsBomb<br>events] --> T
  B[FIFA match<br>report PDFs] --> T
  C[Club<br>finishing] --> T
  D[International<br>results] --> T
  T[Join sources,<br>drop names] --> Q{Quality<br>checks}
  Q -- fail --> K[Keep last<br>good data]
  Q -- pass --> S[(SQLite or<br>Azure SQL)]
  S --> V[One record<br>per match] --> R[Interactive page<br>EN + FR]
```

| Folder | What is in it |
|---|---|
| [`src/perfreview`](src/perfreview) | Loaders, quality checks, database code and page builder |
| [`sql/views.sql`](sql/views.sql) | The match record and other reporting views, for both SQLite and Azure SQL |
| [`config/canada.yaml`](config/canada.yaml) | The team, tournaments and sources |
| [`infra/azure`](infra/azure) | Script for a free, password-free Azure SQL Database, plus access roles |
| [`results`](results) | The team-level data behind the page |
| [`tests`](tests) | Tests for the loaders, database, privacy rules and written claims |
| [`.claude/skills`](.claude/skills/national-team-review/SKILL.md) | A Claude skill for repeating this with another team or tournament |

## Run it

Needs Python 3.12 or newer. Everything else installs with pip.

```bash
pip install -r requirements-dev.txt
export PYTHONPATH=src            # PowerShell: $env:PYTHONPATH = "src"
python -m perfreview run         # downloads about 140 MB the first time
python -m pytest
```

**On Azure SQL Database.** Open [Azure Cloud Shell](https://shell.azure.com) (Bash) and run:

```bash
git clone https://github.com/robertroutledge/canada-soccer-performance-review && cd canada-soccer-performance-review
bash infra/azure/cloudshell.sh plan    # shows what would be created
bash infra/azure/cloudshell.sh run     # creates the free database and runs the whole pipeline on it
```

The first version ran from start to finish on live Azure SQL Database on December 31, 2026, with the same 27,830 rows and results as
the local run. It uses the free tier with a hard stop at the monthly limit, Microsoft Entra sign-in with no passwords, and a firewall rule
for the Cloud Shell session only, which is removed afterwards. The default region is Canada East.
For a Windows computer there is also [`deploy.ps1`](infra/azure/deploy.ps1), which has not been run yet.

## How the data is organized

1. **One record per match.** [`v_record`](sql/views.sql) has one row per team per match, whichever provider covered it.
2. **One rule for who supplies what.** StatsBomb supplies the counts where it covers the match, and FIFA where it does not. Physical
   data always comes from FIFA. Where both cover a match, FIFA's counts are kept beside StatsBomb's for checking.
3. **Kept apart where definitions are too different.** FIFA counts far more crosses than StatsBomb, so only StatsBomb's are used.
4. **One definition per measure**, shown on the page in both languages. FIFA's speed limits differ for men and women, and the page says so.
5. **The sources' own numbers.** Expected goals come from StatsBomb or FIFA. The project counts, adds up and averages what the sources
   provide, and does not estimate anything itself.

## Security, privacy and AI

See [GOVERNANCE.md](GOVERNANCE.md). In short: no passwords, no player names, no redistributed provider data, and AI did
much of the typing. AI also did most of the French, for which the author's French is grateful.

## Licence and credits

Code: [MIT](LICENSE). The data belongs to its providers and is not covered by that licence. Fonts: Public Sans and Sofia Sans
Extra Condensed, under the SIL Open Font License.

<img src="assets/statsbomb-logo.png" alt="StatsBomb" width="230">

Match data provided by StatsBomb. Match reports: FIFA Training Centre. Club data: American Soccer Analysis. Results: Mart Jürisoo.
