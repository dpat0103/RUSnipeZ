<div align="center">
  <img src="RU_snipeZ_logo.png" alt="RU SnipeZ" width="150" />
  <h1>RU SnipeZ</h1>
  <p><strong>Get a Discord message when a seat opens in a full Rutgers section.</strong></p>
  <p>
    <a href="https://rusnipez.com">Website</a> ·
    <a href="https://discord.gg/7cuCT2jJR6">Join the Discord</a> ·
    <a href="#how-it-works">How it works</a> ·
    <a href="#what-was-hard">What was hard</a>
  </p>
  <p>
    <a href="https://github.com/dpat0103/RUSnipeZ/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/dpat0103/RUSnipeZ/actions/workflows/ci.yml/badge.svg"></a>
    <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  </p>
</div>

---

Registering at Rutgers, you find out quickly that the section you need can be full, and that
full does not mean final. People drop and swap all term. But WebReg doesn't tell you when a
seat frees up, and whoever happens to look first gets it. The usual answer is to keep
refreshing.

I built RU SnipeZ to do the refreshing. You tell it which section you want, it checks
Rutgers every 30 seconds, and it messages you when a seat opens, with a button that takes you
to WebReg with the index already filled in.

It began in 2023 as a small Discord bot for a student community. It is now an always-on
service with a public website that keeps a history of every opening it sees.

<p align="center">
  <img src="web/public/discord/alert.png" width="560" alt="A Discord alert saying a section is open, with Register, Snooze 1h, Stop watching and I got in buttons">
</p>

## Using it

It is free, and all you need is Discord.

1. **[Join the server](https://discord.gg/7cuCT2jJR6).**
2. **Find your section.** Use [Search](https://rusnipez.com/search) on the website, or copy the
   five-digit index from WebReg.
3. **Type `/snipe`** and enter the index, or start typing the course name and pick from the list.
4. **Wait for the DM.** When the seat opens, press **Register** and sign in to WebReg as usual.

Discord accounts need to be at least 7 days old. Your first `/snipe` sends a short hello message, so you learn right away if your DMs are
closed rather than when a seat opens.

| Command | What it does |
|---|---|
| `/snipe` | Watch a section, up to 15 per term |
| `/check` | See what you are watching, and send yourself a test alert |
| `/remove`, `/clear` | Stop watching one section, or all of them |
| `/lastopen` | When a section was last open, and how often it opens |
| `/course` | Every section of a course, with live status |
| `/forgetme` | Delete what RU SnipeZ stores about you |

**RU SnipeZ never asks for your NetID or password, and never registers for you.** It tells you
a seat is there. Getting it is still up to you, and some sections also need a special
permission number, which the alert will mention.

### The website

[rusnipez.com](https://rusnipez.com) is open to everyone, with no account.

- **Live:** sections opening and closing as it happens.
- **Search:** every course and section, with live status and its opening history.
- **Insights:** when seats tend to open, how long they last and which classes are fought over.
- **How it works:** the longer version of this page, in plain and technical tabs.

<p align="center">
  <a href="https://rusnipez.com/insights"><img src="docs/images/insights.png" width="820" alt="The Insights page for Spring 2027, showing openings today, how long seats stay open and openings by day"></a>
</p>

## How it works

The short version, from a full class to a message on your phone:

```mermaid
---
config:
  flowchart:
    wrappingWidth: 460
---
flowchart TD
    A["<b>1. You ask</b><br/>Tell the Discord bot which section you want"]
    B["<b>2. It watches</b><br/>Every 30 seconds it asks Rutgers which sections are open"]
    C["<b>3. It notices</b><br/>Your section was full a moment ago, and now it is open"]
    D["<b>4. It double-checks</b><br/>If unusually many sections change at once, it waits to see if that is real"]
    E["<b>5. It tells you</b><br/>Everyone watching that section gets a Discord DM"]
    F["<b>6. You register</b><br/>Press the button and sign in to WebReg yourself"]
    A --> B --> C --> D --> E --> F
```

Two ideas carry most of it. **One check serves everyone:** Rutgers publishes all open sections
in a single list, so one person watching and a thousand people watching cost Rutgers the same.
**An opening is a change:** a section is news only when it was full on the last check and open
on this one, so you are not messaged over and over about a seat that stays open.

For the technically curious, this is what runs where:

```mermaid
flowchart LR
    soc[("Rutgers<br/>course data")]
    subgraph vm["One small Google Cloud VM"]
        service["Python service<br/>poller · Discord bot · API"]
        db[("PostgreSQL")]
    end
    discord["Discord"]
    web["React website<br/>on Vercel"]

    soc -- "open list every 30 s<br/>catalog every 6 h" --> service
    service <--> db
    service -- "alerts and commands" --> discord
    web -- "read-only API" --> service
```

[Architecture](docs/architecture.md) goes further: the path of a single alert, the glitch
guard, retries, `/snipe` and the data model, each with a diagram.

## What was hard

Checking a list every 30 seconds is the easy part. Most of the work has been about not lying
to people.

**Rutgers sometimes serves an old list.** The first time the new service ran live,
thousands of sections seemed to close at once and reopen a minute later. Sampling every few
seconds showed that one of the servers behind Rutgers' address can answer with an incomplete,
out-of-date list just after a refresh. Believed, that would message everyone watching those
sections about seats that do not exist. So a large sudden change is now held until it proves
itself.

**Getting that guard right took three fixes.**

- The guard first waited two minutes. On 20 November and 5 December a bad list lasted about three, and each time roughly 3,700 false closings and reopenings were recorded. I
  removed them from the history and raised the wait to ten minutes.
- In mid-December, Winter term had so few open sections that its bad lists were too small to
  trigger the guard at all, faking around 1,700 openings a day. The threshold dropped from 50
  changes to 10. Nobody was watching a Winter section, so no false alerts went out.
- The guard could also be too suspicious: a real change might be refused for hours. A list
  that keeps being served for an hour is now accepted.

**Course numbers get reused.** Rutgers recycles the five-digit index from term to term. The
original bot kept one "last opened" file with no term in it, so each new term quietly mixed one
course's history into another's: 3,059 of its Spring 2025 indexes turned up in Fall 2026 on
different courses. I did not carry that data forward, and history is now kept per term.

**An alert should not get lost.** The opening and its pending alerts are saved together in one
database transaction, so a crash cannot keep one and drop the other, and the database refuses a
second alert record for the same person and opening. The trade-off: a crash at exactly the wrong
moment, after Discord accepts a message but before that is written down, sends it again. If the
seat closes before a retry, the alert is dropped, and messages already sent are edited to say
the seat is gone.

**It had to run for almost nothing.** The service fits on a free-tier VM, with a budget switch
that stops the machine before costs add up, a cap on outbound traffic, self-restarting jobs,
an outside health check that emails me, and nightly backups.

## How it got here

| When | What changed |
|---|---|
| 2023 | First version: a Discord bot that read course data by automating a web browser across 15 school pages, about 150 seconds a run, New Brunswick undergraduate only. In use through 2024. |
| September 2026 | Replaced the browser scraping with Rutgers' own course data feed: one request per campus, all three campuses. |
| October 2026 | Rebuilt as one always-on service with a database, the glitch guard, a live website and the bot on the new engine. |
| November 2026 | Moved to [rusnipez.com](https://rusnipez.com). |
| December 2026 | Added Insights, then made alerts say when the seat has closed again and how long seats there usually last. |

The original is kept in [`legacy/v1/`](legacy/v1/), flaws included. The
[changelog](CHANGELOG.md) has every release.

**Where it stands, 27 December 2026:** about 16,000 sections tracked across Rutgers' campuses,
and about 18,500 openings recorded since late October. Just under a third of Spring 2027
openings were gone within five minutes. Live figures are on
[Insights](https://rusnipez.com/insights).

Alerts go through Discord only, by
[choice](docs/adr/0001-discord-is-the-only-alert-channel.md): no accounts on the website, and
no email addresses to look after.

## For developers

Python 3.12 (FastAPI, discord.py, SQLAlchemy, Alembic), PostgreSQL 17, and React 19 with
TypeScript and Vite. Tests run against a real PostgreSQL database, and CI adds a migration
drift check and a Docker build.

```
src/rusnipez/   core (detection), soc (Rutgers client), services, bot, api, db
web/            React website
deploy/         server, backup and release scripts
legacy/v1/      the original bot, for reference
```

### Run it locally

Requires Docker, Python 3.12 and Node 24, or 22.12 and later 22.x.

```bash
docker compose up -d db
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"   # .venv/bin/ on macOS and Linux
.venv/Scripts/rusnipez migrate
.venv/Scripts/rusnipez serve
```

The service starts fetching and polling immediately, with API docs at
<http://127.0.0.1:8000/api/docs>. In a second terminal, start the website at
<http://localhost:5173>:

```bash
npm --prefix web install
npm --prefix web run dev
```

The Discord bot starts only when `RUSNIPEZ_DISCORD_TOKEN` and the server ID are set. Terms and
other settings are in [`.env.example`](.env.example) and
[`settings.py`](src/rusnipez/settings.py).

### Tests

```bash
.venv/Scripts/pytest -q                 # needs the database above
.venv/Scripts/ruff check src tests
.venv/Scripts/ruff format --check src tests
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
```

To run the ruff checks before each commit:
`uvx pre-commit install --allow-missing-config`.

### More documentation

- [Architecture](docs/architecture.md): diagrams of how it all fits together
- [Operations runbook](docs/runbook.md): releasing, restoring and fixing it
- [Metric definitions](docs/live-metrics.md): how each number on the site is calculated
- [v3 plan](docs/v3-plan.md): the original plan and decisions

## License

[MIT](LICENSE). RU SnipeZ is a student project and is not affiliated with Rutgers University.
