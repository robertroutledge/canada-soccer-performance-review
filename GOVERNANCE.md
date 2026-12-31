# Data governance, security and responsible use of player information

What this project does today, and what would change if a national team used it with its own data.

## Data licences

| Source | What the terms allow | What this repo does |
|---|---|---|
| [StatsBomb open data](https://github.com/statsbomb/open-data) | Publishing analysis with the StatsBomb logo. No redistribution of the data, no commercial use. | Publishes team totals, charts and code. Shot-level data stays in the git-ignored `data/` folder. |
| [FIFA match reports](https://www.fifatrainingcentre.com/) | Private, non-commercial use. Display on your own site with credit and no implied endorsement ([terms](https://inside.fifa.com/legal/terms-of-service)). | Links to FIFA and shows a few credited team totals. PDFs are never republished, and no FIFA logo is used. |
| [American Soccer Analysis](https://www.americansocceranalysis.com/) | Public API. | Publishes league-level totals only. |
| [International results](https://github.com/martj42/international_results) | Public dataset. | Uses it to calculate ratings. |

This is a non-commercial portfolio project. Any paid or official use needs new agreements with the providers.

## Privacy

- **Only what the question needs.** The question is about teams, so nothing about a named person is stored or published.
- **Names stop early.** Club records are matched to shooters by name in memory. The name column is then dropped. A blocking
  check rejects any load that contains a name, birth date, nationality or body measurement.
- **What stays in the private database.** StatsBomb's numeric player ID remains on shots and club totals. StatsBomb's public
  files link it to a name, so it is treated as personal data: private, and never published.
- **Physical data is summed at once.** FIFA lists distance and speed for each player. The code adds these up to a team total
  and discards the rest.
- **Deleting is simple.** Remove the `data/` folder and, if used, the Azure resource group. Nothing else holds source data.
- **The web page** makes no outside requests and has no cookies, analytics or trackers. GitHub, as the host, keeps its own logs.

## Security

| Control | How |
|---|---|
| No stored secrets | Azure access uses short-lived Microsoft Entra tokens. Password sign-in is switched off on the server. |
| Encrypted connection | TLS 1.2 or higher with certificate checks. The code refuses any host that is not Azure SQL. |
| Narrow network access | One firewall rule for one address, removed when the Cloud Shell run ends. No "allow all Azure services" rule. |
| Least privilege | One person has access today. Separate loader and report reader roles are written for when others need it ([roles.sql](infra/azure/roles.sql)). |
| Safe SQL | Values are always bound parameters. A test tries an injection. |
| Controlled automation | GitHub Actions has read-only access and is pinned to exact commits. Dependabot proposes updates. |
| Locked-down page | A content security policy blocks everything except the page's own script, by hash. |

## Pipeline

- **Checks run before the load.** A failed blocking check rejects the run and keeps the last good data.
- **All or nothing.** Tables are replaced in one transaction, so readers never see half a load.
- **Safe to repeat.** Running twice gives the same data and the same fingerprint.
- **Traceable.** Every run logs its time, code version, row count, content fingerprint and check results.
- **Text is tested too.** The page will not build if the data stops supporting what it says.

## Use of AI

An AI assistant (Claude, by Anthropic) wrote most of the code, ran the analysis and drafted the text, under Robert
Routledge's direction. The project deals with that risk in three ways: calculations live in readable code, tests check them,
and the written claims are checked against the data. No personal or confidential data was given to the assistant.

## Before a national team used this with internal data

1. Agree the purpose, legal basis and retention period for each type of player data, and record consent where it is needed.
2. Keep medical and wellness data in a separate store with its own access list. Give coaches a summary, not the raw data.
3. Add row-level security so staff see only their own squad, and extra protection for players under 18.
4. Turn on database auditing and private networking, and review access every camp.
5. Complete a privacy impact assessment before the first load.
6. Require a person to review any model output before it affects selection or staffing.
