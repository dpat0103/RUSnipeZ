# Architecture

How RU SnipeZ is put together and how data moves through it. For the plain-language version,
start with [How it works](../README.md#how-it-works) in the README. The diagrams are
[Mermaid](https://mermaid.js.org/), so GitHub draws them and they change in the same
pull request as the code they describe. They follow the [C4 model](https://c4model.com/):
the system in its world, then the deployable pieces, then the parts of the one service,
then the flows that matter.

- [1. Context](#1-context)
- [2. Containers](#2-containers)
- [3. Inside the service](#3-inside-the-service)
- [4. Seat opens → DM](#4-seat-opens--dm)
- [5. The change guard](#5-the-change-guard)
- [6. An alert's life](#6-an-alerts-life)
- [7. `/snipe`](#7-snipe)
- [8. Catalog sync](#8-catalog-sync)
- [9. Data model](#9-data-model)

## 1. Context

Who and what RU SnipeZ talks to. It only reads from Rutgers and never signs in as anyone.

```mermaid
flowchart LR
    student(["Student"])
    visitor(["Website visitor"])
    rs["RU SnipeZ"]
    soc[("Rutgers SOC API<br/>openSections.json · courses.json")]
    discord["Discord"]
    webreg["WebReg"]

    rs -- "polls every 30 s,<br/>catalogs every 6 h" --> soc
    student -- "/snipe, /check, buttons" --> discord
    discord <--> rs
    rs -- "alert DM" --> discord
    visitor -- "live feed, history" --> rs
    student -- "Register button<br/>(signs in through CAS)" --> webreg
```

## 2. Containers

What is deployed and where. The service, database and Caddy run with Docker Compose on
one GCP VM ([`compose.prod.yaml`](../compose.prod.yaml)); the website is on Vercel, which
proxies `/api/*` to Caddy ([`vercel.json`](../vercel.json)).

```mermaid
flowchart LR
    browser(["Browser"])
    gha["GitHub Actions<br/>health check every 30 min"]
    discord["Discord"]
    soc[("Rutgers SOC API")]

    subgraph vercel["Vercel"]
        web["React website<br/>Vite · TanStack Query"]
    end

    subgraph vm["GCP VM · Docker Compose"]
        caddy["Caddy<br/>HTTPS, /api/* only"]
        service["rusnipez service<br/>one Python process"]
        db[("PostgreSQL 17")]
    end

    browser --> web
    web -- "/api/* rewrite" --> caddy
    gha -- "GET /api/v1/stats" --> web
    caddy --> service
    service <-->|"SQL, LISTEN/NOTIFY"| db
    service -- "httpx" --> soc
    service <-->|"gateway + REST"| discord
```

## 3. Inside the service

`rusnipez serve` starts FastAPI, and its lifespan starts every background job
([`workers.py`](../src/rusnipez/services/workers.py)). The bot and its jobs only start
when a Discord token is set ([`bot/client.py`](../src/rusnipez/bot/client.py)).
The jobs never call each other: they share data through PostgreSQL, and the one
real-time signal is `NOTIFY alerts`. Each job is restarted if it crashes
([`supervisor.py`](../src/rusnipez/services/supervisor.py)). If a detection job keeps
crashing the process exits so Docker restarts it, while the bot retries forever so that
Discord trouble never stops seat checks.

```mermaid
flowchart TB
    soc[("Rutgers SOC API")]
    discord["Discord"]
    web["Website"]

    subgraph proc["rusnipez service"]
        direction TB
        api["FastAPI read API<br/>/api/v1/…"]
        subgraph workers["run_workers · TaskGroup"]
            poller["TermPoller × each active term<br/>every 30 s, backoff on errors"]
            catalog["catalog_loop<br/>every 6 h"]
            prune["prune_loop<br/>hourly"]
            subgraph bot["run_bot (if token set)"]
                client["SnipeBot<br/>slash commands, alert buttons"]
                dispatcher["Dispatcher<br/>LISTEN alerts"]
                live["LiveChannels<br/>#live-openings, #status, #admin-log"]
                closed["ClosedAlerts<br/>edits sent DMs"]
            end
        end
    end

    db[("PostgreSQL")]

    poller -- "openSections.json" --> soc
    catalog -- "courses.json" --> soc
    poller -- "openings, polls, alerts + NOTIFY" --> db
    catalog -- "catalogs, sections" --> db
    prune -- "old polls, stale watches,<br/>orphaned alerts" --> db
    db -- "NOTIFY alerts" --> dispatcher
    dispatcher -- "lease + record" --> db
    client -- "watches" --> db
    live -- "new openings, stats" --> db
    closed -- "sent alerts, seat closed" --> db
    closed --> discord
    api -- "read only" --> db
    dispatcher -- "DM / private thread" --> discord
    client <--> discord
    live --> discord
    web --> api
```

## 4. Seat opens → DM

The main flow. An opening and its alerts are written in **one transaction**, so either
both exist or neither does. PostgreSQL delivers the `NOTIFY` only on commit, so the
dispatcher never wakes up for alerts it can't see yet. The median time from the check to
the DM is about two seconds.

```mermaid
sequenceDiagram
    autonumber
    participant P as TermPoller
    participant SOC as Rutgers SOC
    participant G as ChangeGuard
    participant DB as PostgreSQL
    participant D as Dispatcher
    participant N as DiscordNotifier
    participant U as Student

    P->>SOC: GET openSections.json
    SOC-->>P: set of open indexes
    P->>DB: BEGIN, read open set (openings WHERE closed_at IS NULL)
    P->>P: diff_open_sets(previous, current)
    P->>G: should_apply(changes, snapshot)?
    alt held (mass change, see §5)
        P->>DB: insert poll(status=held), COMMIT
    else applied
        P->>DB: insert openings (opened_at, open_detected_after = last ok poll)
        P->>DB: close openings that left the set
        opt not the first poll for the term
            P->>DB: queue_alerts: one row per watcher<br/>(skip banned, snoozed and departed, ON CONFLICT DO NOTHING)
            P->>DB: NOTIFY alerts
        end
        P->>DB: insert poll(status=ok), COMMIT
    end
    DB-->>D: NOTIFY alerts (on commit)
    D->>DB: drop due alerts whose seat has already closed
    D->>DB: claim: lease due alerts (FOR UPDATE SKIP LOCKED), attempts+1
    D->>N: send(job) for each identity
    N->>U: DM with Register, Snooze 1h, Stop watching, I got in
    alt DMs closed
        N->>U: post in private thread under #bot-commands
    end
    D->>DB: record sent / pending (backoff) / failed
```

The dispatcher also wakes every 15 seconds without a `NOTIFY`, which picks up retries
and anything queued while it was disconnected. It reconnects if the listening connection
drops. An alert says how long seats in that section usually last when there are at least three
timed closures from the past 30 days. When the seat closes again, the sent message is edited to
say so and loses its Register button.

## 5. The change guard

Rutgers' endpoint is load-balanced, and one backend sometimes serves a frozen,
out-of-date list. A poll that changes at least `max(10, 2% of open sections)` is held
until the change has lasted ten minutes. If the list recovers first, nothing is recorded
and the held snapshot's fingerprint is remembered (up to 32). That exact snapshot is refused
when it returns, unless it is then served without a break for an hour, so that one lagging
server cannot block a real change for good. Each poll stores its fingerprint, so a restart
does not reset the guard ([`core/detection.py`](../src/rusnipez/core/detection.py)).

```mermaid
stateDiagram-v2
    [*] --> Normal
    Normal --> Normal: small change → apply
    Normal --> Holding: mass change → hold, start timer
    Holding --> Holding: mass change, under 10 min → hold
    Holding --> Normal: mass change lasts 10 min → apply
    Holding --> Normal: list recovers → apply,<br/>remember held snapshots as stale
    Normal --> Refusing: known stale snapshot → hold
    Refusing --> Refusing: served under 1 h → hold
    Refusing --> Normal: list recovers, or served for 1 h → apply
```

The first poll of a term (empty stored set) is always applied as a baseline and queues no
alerts: those sections were open before tracking began.

## 6. An alert's life

`alerts` is an outbox table. The unique `(watch_id, opening_id)` key means each watcher
has one alert row per opening, across restarts and retries. Delivery is at least once: a
lease means a crash mid-send causes a resend rather than a lost alert ([`services/alerts.py`](../src/rusnipez/services/alerts.py)).

```mermaid
stateDiagram-v2
    [*] --> pending: queued in the poll transaction
    pending --> leased: dispatcher claims (lease 2 min)
    leased --> pending: process died → lease expires
    leased --> sent: any identity reached
    leased --> pending: retry (rate limit, outage)<br/>backoff 30 s → 8 min
    leased --> failed: refused, no identity,<br/>or 6 attempts
    pending --> failed: watch removed (prune_loop)
    pending --> failed: seat closed before send
    sent --> acted: Snooze 1h · Stop watching · I got in
    sent --> [*]
    failed --> [*]
    acted --> [*]
```

`leased` isn't stored as its own status. It's a `pending` row whose `next_attempt_at` is
pushed into the future. A refused delivery (closed DMs and no usable thread) sets
`identities.delivery_failed_at`, and the next success clears it.

## 7. `/snipe`

Every watch goes through [`services/watches.py`](../src/rusnipez/services/watches.py), so
the limits are the same for any entry point. A person's first watch also sends a short hello
DM, and the reply warns them if their DMs are closed. Locking the user's row keeps two commands
sent at the same moment from both getting under the 15-watch limit.

```mermaid
sequenceDiagram
    autonumber
    actor U as Student
    participant B as SnipeBot
    participant W as watches service
    participant DB as PostgreSQL

    U->>B: /snipe section (autocomplete from sections)
    alt account younger than 7 days
        B-->>U: refused (ephemeral)
    else
        B->>DB: BEGIN
        B->>W: resolve_section(terms, input)
        B->>W: user_for("discord", id) (creates user on first use)
        B->>W: add_watch(limit=15)
        W->>DB: SELECT user FOR UPDATE
        W->>DB: duplicate? under the limit? section listed or open?
        W->>DB: insert watch
        W-->>B: added · duplicate · limit · unknown · banned
        B->>DB: section details, open now, last seen open, then COMMIT
        B-->>U: embed (+ Register button if open now)
    end
```

## 8. Catalog sync

Every 6 hours, for each active term and each campus. It skips the write if nothing
changed, and rejects a catalog that suddenly shrinks, which protects against broken
upstream responses here as well. A catalog Rutgers fails to serve is retried after 1, 2 and 5
minutes and then every 15 ([`services/catalog.py`](../src/rusnipez/services/catalog.py)).

```mermaid
flowchart LR
    start(["catalog_loop tick"]) --> fetch["GET courses.json<br/>term × campus"]
    fetch --> empty{"empty?"}
    empty -- "yes (off-campus only)" --> skip(["skip"])
    empty -- no --> etag{"etag same as stored?"}
    etag -- yes --> unchanged(["unchanged"])
    etag -- no --> trunc{"truncated?<br/>0 sections or big drop"}
    trunc -- yes --> rejected(["rejected, warn"])
    trunc -- no --> write["upsert catalogs (gzipped payload)<br/>replace sections rows"]
    write --> count["log open sections in no catalog"]
```

## 9. Data model

From [`db/models.py`](../src/rusnipez/db/models.py). `openings` rows with
`closed_at IS NULL` *are* the current open set, so there's no separate state table that
could drift. A section Rutgers stops listing is marked `removed_at`, not deleted, so past
openings keep their names. `watches.index` has no foreign key to `sections`, because Rutgers opens some
sections before listing them.

```mermaid
erDiagram
    terms ||--o{ catalogs : "has"
    terms ||--o{ sections : "lists"
    terms ||--o{ openings : "records"
    terms ||--o{ polls : "logs"
    terms ||--o{ watches : "scopes"
    users ||--o{ identities : "reached via"
    users ||--o{ watches : "owns"
    watches |o--o{ alerts : "SET NULL on delete"
    openings ||--o{ alerts : "triggers"
    alerts ||--o{ alert_deliveries : "attempts"
    terms ||--o{ poll_hours : "summarizes"

    terms {
        string code PK
        string name
        datetime tracking_started_at
    }
    catalogs {
        string term PK
        string campus PK
        string etag
        int section_count
        bytes payload_gzip
    }
    sections {
        string term PK
        string index PK
        string course_code
        string course_title
        bool spn
        datetime removed_at
    }
    openings {
        bigint id PK
        string term
        string index
        datetime opened_at
        datetime open_detected_after
        datetime closed_at
    }
    polls {
        bigint id PK
        string term
        string status "ok, held, error"
        int opened
        int closed
        string snapshot "fingerprint"
    }
    poll_hours {
        string term PK
        datetime hour PK
        int checks
        int held
    }
    users {
        bigint id PK
        datetime banned_at
        datetime last_active_at
    }
    identities {
        bigint id PK
        bigint user_id FK
        string provider
        string subject
        bigint fallback_channel_id
        datetime left_server_at
    }
    watches {
        bigint id PK
        bigint user_id FK
        string term
        string index
        datetime snoozed_until
    }
    alerts {
        bigint id PK
        bigint watch_id FK
        bigint opening_id FK
        string status "pending, sent, failed"
        int attempts
        datetime next_attempt_at
        string action
    }
    alert_deliveries {
        bigint id PK
        bigint alert_id FK
        string status "sent, retry, refused"
        string message_ref
    }
```
