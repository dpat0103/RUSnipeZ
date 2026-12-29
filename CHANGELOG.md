# Changelog

Notable changes to RU SnipeZ, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/): patch releases only fix things, minor releases
add features. Each version is also a GitHub release with the same notes.

## [Unreleased]

### Added

- How it works shows the whole alert journey as one visual flow, from picking a section to
  registering, with everything RU SnipeZ checks at each step. (#210)
- Alerts say how long seats in that section usually last, when there are at least three
  timed closures from the past 30 days. (#171)
- Links to rusnipez.com show a preview card with a title, description and image when shared in
  Discord, iMessage or a group chat. (#157)
- `/forgetme` deletes what RU SnipeZ stores about you, after a confirmation: your Discord ID,
  your watches and where your alerts were sent. (#173)

### Fixed

- A real change could be refused for hours, with no alerts, if one Rutgers server that was
  behind answered during the outage guard's wait. A list that keeps being served for an hour is
  now accepted. (#189)
- Winter 2027 recorded about 1,700 false openings a day from 16 December. With few sections
  left open, Rutgers' stale lists changed fewer than the 50 sections it took for the outage
  guard to hold a check. The minimum is now 10, so small terms are protected too. No false
  alerts were sent. (#187)
- `robots.txt` and `sitemap.xml` are real files. Both used to return the website's HTML page,
  so search engines had no sitemap to read. (#156)
- The website no longer downloads a 1 MB logo to show it at 32 pixels. The header, the previews
  and the browser tab icon use a 4 kB copy. (#159)
- When Rutgers fails to serve a catalog, the service retries just that catalog after 1, 2 and 5
  minutes and then every 15, instead of waiting 6 hours. Until a catalog syncs, its new
  sections can't be watched. (#160)
- Private alert threads said only you and the bot can see them. Server admins can too, and the
  message now says so. (#173)

## [3.12.0] - 2026-12-12

### Added

- `GET /api/v1/meta` returns `rules`: the outage guard's wait and thresholds, the watch
  limit, the minimum Discord account age, the catalog refresh interval and how long the
  check log is kept. How it works quotes these instead of its own copies, so it changes
  when the service does. (#145)
- How it works tells where RU SnipeZ came from: a dated timeline from the 2023 Discord bot
  to Insights, and a then-and-now table of how course data, coverage, checking, history
  and testing changed. (#148)

### Changed

- How it works' Overview is rebuilt to read in a minute: four live numbers that each say
  why they matter (how often full sections open this term, the share taken within 5
  minutes, the check interval, check-to-DM time), the term's most-opened section as a real
  example, the four steps from an open seat to your DM, when to use the bot, Search or
  Insights, the term's weekday-by-hour chart, and short ground rules. The glossary is
  folded away and opens for links to it. (#146)
- How it works' Engineering tab opens with a jump list, and each section starts with why it
  exists. New: a table of design decisions with what each one costs, the outage guard told
  as a dated incident log (including the two stale lists that got through), and how the
  service stays up: self-restarts, outside health checks, backups and cost caps. Detail
  such as pseudocode, ranking weights, metric definitions and tables is folded away.
  (#147)
- The homepage stat tiles have a heading with a **See insights by day, week and month**
  button beside it, instead of a link at the end of the caption. (#140)
- Each homepage stat tile explains itself: point at it, tab to it or tap it to see what
  the number counts and its caveats. This replaces the **What these numbers mean**
  section under the tiles. (#141)

### Fixed

- How it works said the outage guard waits 2 minutes and that no stale list from Rutgers had
  ever been recorded. It waits 10 minutes, and the page now tells what happened on 20
  November and 5 December. Its counts of open indexes and catalog sections come from the
  live data instead of figures typed in months ago, the Overview's numbers follow the term
  picked in the header, and the page covers Insights, the Location filter, the Insights
  endpoints, the newer tables and the alert changes from 3.11. The Overview's 50-minute
  "median seat life" gave way to the share of freed seats taken within 5 minutes, the same
  figure the Insights page shows. (#144)

## [3.11.0] - 2026-12-11

### Added

- Search has a **Location** filter for where a section meets: College Avenue, Busch,
  Livingston, Cook / Douglass and Downtown New Brunswick (Newark and NJIT on the Newark
  campus). A section matches if any of its meetings is there, and online sections never
  match. (#137)
- Alert DMs now update when the seat closes again: "🔴 Closed again after 2 min", the
  Register button goes away, and the title no longer says the section is open. Applies to
  alerts sent from this release on. (#121)
- Your first `/snipe` now sends a short DM, and if your DMs from the server are closed the
  reply says so right away, with how to fix it, instead of you finding out when a seat
  opens. `/check` has a **Send me a test alert** button that shows exactly where your
  alerts land, DM or private thread. (#120)

### Changed

- The service reports its real version: the API docs and the User-Agent sent to Rutgers
  said 3.0.0 and 2.0. (#134)

### Fixed

- After a database restart or a dropped connection, alerts stopped arriving within about a
  second and fell back to a check every 15 seconds until the service restarted. The alert
  sender now notices the lost connection and reconnects on its own. (#129)
- During a registration rush, slow database replies could make Discord show "The
  application did not respond", leaving it unclear whether a watch was added. Every
  command and button that reads the database now acknowledges Discord first and answers
  when the result is ready. (#123)
- People who left the Discord server kept getting alerts posted to a private thread they
  could no longer see, and a failed attempt to add someone to their alert thread could
  create a new thread on every retry. Alerts for people who left are now paused, their
  watches are kept, and using any command after rejoining turns alerts back on. Each
  person gets at most one alert thread. `/admin stats` shows how many people left. (#122)
- An alert retried after its seat had already closed still said the seat was open. Such
  alerts are now dropped instead of sent. (#121)
- A restart while Rutgers was serving an out-of-date list made the service forget it, so
  that list could be recorded as thousands of false closings and openings. Each check now
  stores a fingerprint of the list, and the outage guard picks up where it left off after
  a restart. (#61)

## [3.10.1] - 2026-12-08

### Fixed

- A Discord failure, such as a rejected token or a crash in the live channels, could stop
  seat checks and alerts while the site kept answering. Each background job now restarts
  on its own after a crash, the bot keeps retrying without affecting checks, and if checks
  themselves keep failing the service restarts instead of running half-broken. (#118)
- Alerts that could not be delivered were recorded but never reported. They are now posted
  to `#admin-log`, `/api/health` reports how many alerts are waiting and for how long, and
  the scheduled health check emails when alerts have been stuck for over five minutes.
  (#125)

## [3.10.0] - 2026-12-07

### Added

- An **Insights** page at `/insights`, in the nav and linked under the Live tiles. Switch
  between Day, Week and Month to see openings so far this period next to the last one, the
  median time seats stay open, and the share gone within 5 minutes; openings per day, week
  or month since tracking began; how long seats stay open over the whole term (median,
  middle half, and the share gone within 1, 5 and 30 minutes); and a weekday-by-hour chart
  of when seats open, with the busiest day and hour. Every chart works with a mouse, touch
  or the arrow keys and has a table view. Terms that are no longer checked stay viewable
  under "Past terms" in the term picker. (#104)
- **Most contested** on the Insights page: the sections that open most often, the sections
  whose seats go fastest (median open time, among sections with at least three timed
  closures), and the courses with the most openings, for the whole term or the current
  day, week or month. Filter by campus and department; each section links to its search
  result. Backed by `GET /api/v1/terms/{term}/insights/contested`. (#104)
- `GET /api/v1/meta` lists `pastTerms`: terms tracked before but no longer checked. (#104)
- `GET /api/v1/terms/{term}/insights?period=day|week|month`: openings and how long seats
  stay open for one term, grouped by Eastern day, week (from Monday) or month. It returns
  one bucket per period since tracking began, this period and the one before it, the whole
  term, the median and quartiles of open time, the share of seats gone within 1, 5 and 30
  minutes, and openings by weekday and hour. It also answers for terms that are no longer
  checked, cached for days since their numbers no longer change. (#104)

## [3.9.1] - 2026-12-06

### Changed

- The Live page drops the Check to DM, Got in and Seat data age tiles. Alerts sent stays, and
  a delay still shows as "Open at last update" on the first tile. With an odd number of
  tiles the first one spans two columns so the grid stays even. (#101)

### Fixed

- The How it works page showed checks a day added up across terms (about 5,750) next to
  "30 s between checks", twice what the Live page shows. It now shows the same per-term
  figure as the Live page, labeled "per term", and no longer falls back to a figure that
  assumed two terms. The Live page's checks tile and notes say the count is for this term. (#102)
- A section Rutgers stops listing (usually a cancellation) keeps its course code, title and
  section number in the latest-changes feed, `#live-openings`, alerts, `/lastopen` and the
  section's history, instead of losing them at the next catalog sync. Catalog sync now marks
  such sections `removed_at` rather than deleting them; they no longer count as tracked or
  show in `/snipe` and `/course`, and come back if Rutgers lists them again. Searching a
  removed index on the website says when Rutgers dropped it. Migration `0009`. Sections
  deleted before this release can't be restored. (#60)
- A stale list from Rutgers that lasted about three minutes on 5 December (and on 20
  November) got past the outage guard's 2-minute wait and was recorded as about 3,700
  sections closing and reopening, so the Live page showed 3,754 openings in 24 hours instead
  of about 105. The guard now waits 10 minutes before trusting a mass change; the usual
  30-60 second stale lists still clear as soon as Rutgers recovers. Both false events were
  removed from the history. (#110)

## [3.9.0] - 2026-12-04

### Added

- The Discord preview on the search page can be hidden on wide screens. The search results
  then take one centered column, the choice is remembered across visits, and a button in the
  corner (or sniping a section) brings the preview back. (#95)
- Hourly check totals per term (checks, held and failed checks, minutes covered, changes
  applied) are kept in `poll_hours` after the 14-day poll log is pruned, so weekly and
  monthly service metrics have history to draw on. Migration `0008`. (#103)

### Fixed

- The service pins `opentelemetry-api` below 1.46: FastAPI 0.165 fails every API request with
  1.46, so a fresh install or Docker build would ship a broken API. (#97)

## [3.8.0] - 2026-11-29

### Added

- Each user's last activity is recorded, to the hour, from bot commands and alert buttons.
  `/admin stats` shows how many people were active this week. (#67)
- Every attempt to deliver an alert is recorded per channel in `alert_deliveries`: which
  identity was tried, when, and whether it was sent, refused or retried. (#68)

### Changed

- User rows are never deleted, so the count of people who have used RU SnipeZ can only grow.
  Deleting an account removes its identities and watches and keeps the bare row; a merged
  duplicate points at the user it joined. `/admin stats` shows the lifetime count. (#66)

## [3.7.0] - 2026-11-28

### Added

- Weekly Dependabot PRs for the website's npm packages and GitHub Actions, a pull request
  template, this changelog, and pre-commit hooks that run ruff like CI does. (#34)

### Changed

- The website moved to [rusnipez.com](https://rusnipez.com). The bot's links and images
  point there, and the old `ru-snipez.vercel.app` address redirects to it. (#57)

### Fixed

- Queued alerts are due at the time the opening was seen, not by the database's clock, so
  delivery no longer depends on the app and Postgres clocks agreeing. (#36, #37)

## [3.6.0] - 2026-11-15

### Added

- `/snipe` on a closed section shows when it was **last open** ("3 days ago"), or "No
  openings seen yet".
- `/check` adds `last open …` to each closed section.
- Same definition as `/lastopen` and the website, and the website's Discord preview shows it
  too. (#32, #33)

## [3.5.0] - 2026-11-15

### Added

- **#welcome** is a friendly start: what RU SnipeZ does, a three-step quick start, clickable
  links to the channels that matter, and buttons to the website.
- **#rules** holds six short server rules, ready to be the rules channel for Discord's
  Community features.
- **#how-to** walks through finding an index, `/snipe`, the alert and its buttons, turning
  DMs on, and managing your list, with a real screenshot for each step.
- **#wins** is where members share how they got in, one post every 6 hours.
- `deploy/discord/README.md` lists the Server Settings the owner sets by hand: Community,
  rules screening, onboarding, AutoMod and safety defaults.

### Changed

- `discord-setup` keeps channels in order and only edits a page when its content changes.
  (#30, #31)

## [3.4.0] - 2026-11-15

### Changed

- `#live-openings` logs every section as it opens, not only watched ones. Lines are packed
  into as few messages as fit, at most 5 per check, the last ending in "and N more" during
  a burst. (#28, #29)

## [3.3.1] - 2026-11-15

### Fixed

- New members no longer get Discord's default permissions. `discord-setup` trims @everyone
  to reading, chatting, reacting, links, attachments, slash commands and nicknames. (#26,
  #27)
- #general, #support and #feedback have 5 seconds of slow mode.

## [3.3.0] - 2026-11-09

### Added

- Nightly database dumps also go to a private Cloud Storage bucket: every night's dump for
  30 days, plus one per month kept indefinitely. The upload account cannot overwrite or
  delete dumps, and `deploy/status.sh` shows the last upload. (#24, #25)
- Each semester's openings, sections and catalogs are exported nightly as gzipped CSV and
  JSON under `archive/<term>/`.

### Fixed

- Live-page metrics are scoped to a semester, and feed dates no longer overlap with section
  indexes. (#23)

## [3.2.0] - 2026-10-24

### Added

- The Discord bot runs in the service, locked to the community server, with its layout
  applied from code. (#14)
- `/snipe`, `/check`, `/remove` and `/clear`; DM alerts with Register, Snooze, Stop watching
  and I got in; a private-thread fallback for closed DMs. (#16)
- `/lastopen`, `/course` and owner-only `/admin`; #live-openings, #status and #admin-log;
  alerts sent, check-to-DM time and "I got in" on the website. (#18)

## [3.1.0] - 2026-10-24

### Added

- Users, identities, watches and an alerts outbox. (#8)
- One watch service with a 15-per-term limit that holds under concurrent requests. (#10)
- Alerts are queued in the same transaction as each opening and sent by a dispatcher woken
  by PostgreSQL NOTIFY, with leases and retries. (#12)

## [3.0.0] - 2026-10-23

### Added

- The rewritten engine: polls Rutgers every 30 seconds per term, with a change guard
  against the stale snapshots Rutgers sometimes serves.
- Read API and website: live feed, search with seat history, How it works.
- Off-campus locations are synced and named; sections Rutgers has not listed yet are
  labeled.
- Runs on a GCP VM behind Caddy, with a budget kill switch, egress cap and nightly backups.

[Unreleased]: https://github.com/dpat0103/RUSnipeZ/compare/v3.12.0...HEAD
[3.12.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.11.0...v3.12.0
[3.11.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.10.1...v3.11.0
[3.10.1]: https://github.com/dpat0103/RUSnipeZ/compare/v3.10.0...v3.10.1
[3.10.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.9.1...v3.10.0
[3.9.1]: https://github.com/dpat0103/RUSnipeZ/compare/v3.9.0...v3.9.1
[3.9.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.8.0...v3.9.0
[3.8.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.7.0...v3.8.0
[3.7.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.6.0...v3.7.0
[3.6.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.5.0...v3.6.0
[3.5.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.4.0...v3.5.0
[3.4.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.3.1...v3.4.0
[3.3.1]: https://github.com/dpat0103/RUSnipeZ/compare/v3.3.0...v3.3.1
[3.3.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/dpat0103/RUSnipeZ/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/dpat0103/RUSnipeZ/releases/tag/v3.0.0
