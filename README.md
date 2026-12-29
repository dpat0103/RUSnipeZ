<div align="center">
  <img src="RU_snipeZ_logo.png" alt="RU SnipeZ" width="140" />
  <h1>RU SnipeZ</h1>
  <p><strong>Your class is full. Get a Discord message the moment a seat opens.</strong></p>
  <p>
    <a href="https://rusnipez.com"><strong>rusnipez.com</strong></a> ·
    <a href="https://discord.gg/7cuCT2jJR6"><strong>Join the Discord</strong></a> ·
    <a href="#how-it-works">How it works</a>
  </p>
</div>

<a href="https://rusnipez.com"><img src="docs/images/live.png" alt="The RU SnipeZ home page: Snipe your seat, with course search, a live feed of openings and a Discord alert on a phone"></a>

## The problem

If you've registered at Rutgers, you know the feeling. The section you need says closed, and
the rest of your schedule depends on it.

Closed isn't final, though. People drop and swap all term. Catching one of those seats is the
hard part:

- **Nothing tells you.** A seat frees up and WebReg stays quiet.
- **Seats go fast.** About 3 in 10 openings for Spring 2027 were gone within five minutes.
- **It happens at any hour.** Openings have shown up in 145 of the 168 hours in a week,
  including while you're in class or asleep.
- **Refreshing doesn't scale.** Nobody can check the same index every few seconds for weeks.

## What RU SnipeZ does

You pick the section. RU SnipeZ checks Rutgers every 30 seconds and messages you when a seat
opens, with a button that takes you to WebReg with the index already filled in. It's free, it
never asks for your NetID or password, and it never registers for you.

It started in 2023 as a small Discord bot for a student community. Today it follows about
16,000 sections across New Brunswick, Newark, Camden and off-campus locations, and it has
recorded more than 18,000 openings since October 2026.

## How it works

Every step, and everything RU SnipeZ checks before it messages you:

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/flow-mobile.png">
  <img src="docs/images/flow.png" alt="Six steps. 1: you pick a section with /snipe. 2: RU SnipeZ asks Rutgers which sections are open every 30 seconds, for all campuses. 3: a section that was full and is now open counts as an opening. 4: a sudden flood of changes is held for 10 minutes in case Rutgers sent an old list. 5: everyone watching gets a Discord DM, longest waiting first, with a private thread if DMs are closed. 6: you register on WebReg yourself, and the message updates if the seat closes.">
</picture>

The [How it works page](https://rusnipez.com/how-it-works) covers the same ground on the site.

## What you get

### Alerts in Discord

<p align="center">
  <img src="docs/images/discord.png" width="600" alt="Three messages from the bot: now watching a section, your snipe list, and a seat open alert with Register, Snooze 1h, Stop watching and I got in buttons">
</p>

The bot can also tell you how often a section opens (`/lastopen`) and list a course's sections
with live status (`/course`).

### History for every section

Not sure a section is worth waiting on? [Search](https://rusnipez.com/search) shows how often
it has opened, how long the seat usually lasts and what time of day it tends to happen.

<p align="center">
  <img src="docs/images/section-history.png" width="820" alt="A closed section on the website, showing 12 openings in 30 days, a typical open time of 52 minutes and a chart of when it opens">
</p>

### The bigger picture

[Insights](https://rusnipez.com/insights) shows when seats open across Rutgers, how long they
last and which classes people fight over.

<p align="center">
  <img src="docs/images/insights.png" width="820" alt="The Insights page for Spring 2027: openings today, median open time, share gone within 5 minutes and openings by day">
</p>

## Built so you can trust the alert

An alert is only useful if the seat is real, and Rutgers' data has some quirks:

- **Old lists.** Rutgers sometimes serves an outdated list of open sections, where thousands
  seem to close and reopen at once. RU SnipeZ holds a change like that until it proves itself.
- **Recycled index numbers.** The same five digits can mean a different class next term, so
  history is kept term by term.
- **Crashes.** An opening and its alerts are saved together, so a restart can't keep one and
  lose the other.

## Get started

1. **[Join the Discord](https://discord.gg/7cuCT2jJR6).** Your account needs to be at least 7
   days old.
2. **Type `/snipe`** with your section's index, or start typing the course name. You can watch
   up to 15 sections a term.
3. **Keep DMs from the server on,** and register when the message lands.

## Under the hood

Python, FastAPI, discord.py and PostgreSQL on the back end, React and TypeScript on the front.

[Architecture](docs/architecture.md) ·
[Run it locally](docs/development.md) ·
[Changelog](CHANGELOG.md) ·
[Original 2023 bot](legacy/v1/)

---

<sub>[MIT license](LICENSE). RU SnipeZ is a student project and is not affiliated with Rutgers
University.</sub>
