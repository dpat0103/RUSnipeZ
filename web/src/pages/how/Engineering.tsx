import type { ReactNode } from "react";
import { useStats } from "../../api/hooks";
import type { Meta } from "../../api/types";
import {
  AlertFlow,
  ArchitectureDiagram,
  ChangeGuardDiagram,
  DataModel,
  PollCycle,
  TimingDiagram,
} from "../../components/Diagrams";
import { GITHUB_URL } from "../../lib/config";
import { duration, formatCount, formatPercent } from "../../lib/format";
import { useTerm } from "../../lib/hooks";
import { live } from "./live";
import { Figures } from "./parts";

const SECTIONS = [
  ["decisions", "Design decisions"],
  ["detecting", "Detecting an opening"],
  ["guard", "The stale-list guard"],
  ["alerts", "Delivering alerts"],
  ["bot", "The Discord bot"],
  ["staying-up", "Staying up"],
  ["data", "Data and history"],
  ["search", "Search"],
  ["api", "API"],
  ["stack", "Stack and testing"],
] as const;

type SectionId = (typeof SECTIONS)[number][0];

function Section({ id, why, children }: { id: SectionId; why: ReactNode; children: ReactNode }) {
  const title = SECTIONS.find(([key]) => key === id)![1];
  return (
    <section className="eng-section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <p className="eng-why">{why}</p>
      {children}
    </section>
  );
}

/** For developers and the technically curious: how it is built, and why that way. */
export function Engineering({ meta }: { meta: Meta }) {
  const { term, info } = useTerm();
  const stats = useStats(term, term !== undefined);
  const nb = info?.catalogs.find((c) => c.campus === "NB");
  const { pollSeconds, rules } = meta;
  const wait = duration(rules.changeGuardSeconds);

  return (
    <div className="eng">
      <p className="lead">
        One Python service checks Rutgers, detects openings, stores them in PostgreSQL, sends Discord alerts
        and serves a read-only API. The bot runs inside that process, and this website reads the API through
        a CDN.
      </p>

      <Figures
        items={[
          {
            value: live(info?.openCount, formatCount, !info),
            label: "open indexes in the last check",
            why: "One response per term lists every open section at Rutgers.",
          },
          {
            value: `${pollSeconds} s`,
            label: "between checks",
            why: "Rutgers caches the list for 30 seconds, so faster gets the same data.",
          },
          {
            value: wait,
            label: "change guard hold",
            why: "Longer than any stale list seen. Ordinary checks are never delayed.",
          },
          {
            value: live(stats.data?.medianAlertSeconds7d, (s) => `${s.toFixed(1)} s`, stats.isPending),
            label: "check to Discord DM, median",
            why: "Measured on every delivered alert over 7 days.",
          },
        ]}
      />

      <nav className="eng-toc" aria-label="On this page">
        <span>On this page</span>
        <ol>
          {SECTIONS.map(([id, title]) => (
            <li key={id}>
              <a href={`#${id}`}>{title}</a>
            </li>
          ))}
        </ol>
      </nav>

      <Section
        id="decisions"
        why="Each choice below trades something away. These are the ones that shape everything else."
      >
        <ArchitectureDiagram config={meta} />
        <div className="wide-table">
          <table className="decisions" aria-label="Design decisions">
            <thead>
              <tr>
                <th scope="col">Decision</th>
                <th scope="col">Why</th>
                <th scope="col">What it costs</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">One shared check per term, not one per user</th>
                <td>
                  Rutgers lists every open index in one response. One request serves every watcher, so
                  1 watcher and 1,000 cost Rutgers the same.
                </td>
                <td>Everyone shares the same {pollSeconds} s check interval.</td>
              </tr>
              <tr>
                <th scope="row">Check every {pollSeconds} s</th>
                <td>
                  Rutgers sends the list with <code>Cache-Control: max-age=30</code>. Checking faster
                  returns the same answer.
                </td>
                <td>A seat can be open for up to one interval before anyone knows.</td>
              </tr>
              <tr>
                <th scope="row">PostgreSQL is the alert queue</th>
                <td>
                  The check that records an opening queues its alerts in the same transaction, and{" "}
                  <code>NOTIFY</code> wakes the sender. A crash cannot save one and lose the other, and
                  there is no Redis or broker to run.
                </td>
                <td>
                  Delivery is at least once, so a unique (watch, opening) key is what stops duplicates.
                </td>
              </tr>
              <tr>
                <th scope="row">One asyncio process</th>
                <td>
                  Checks, catalog sync, alert sending, the bot and the API share one event loop and fit in
                  a 512 MiB container on a free e2-micro VM. One thing to deploy and watch.
                </td>
                <td>
                  A crash in one part could stop the others, so each job restarts itself and the service
                  restarts if checks keep failing.
                </td>
              </tr>
              <tr>
                <th scope="row">Wait {wait} before trusting a mass change</th>
                <td>
                  Stale lists repeat across checks, so two matching checks prove nothing. Only time tells
                  them apart.
                </td>
                <td>A genuine mass change would appear {wait} late. None has been seen yet.</td>
              </tr>
              <tr>
                <th scope="row">Search runs in the browser</th>
                <td>
                  A campus catalog is a few hundred kB gzipped and changes a few times a day. Scoring it in
                  memory takes milliseconds, with no request per keystroke and no search server.
                </td>
                <td>The first search on a campus downloads its catalog.</td>
              </tr>
              <tr>
                <th scope="row">Read-only website, alerts on Discord</th>
                <td>
                  No accounts, passwords or personal data on the site, and the CDN can answer almost every
                  visitor request.
                </td>
                <td>Students need Discord to get alerts.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Section>

      <Section
        id="detecting"
        why={
          <>
            An opening is a set difference: the indexes open now that were not open on the last check.
          </>
        }
      >
        <PollCycle config={meta} />
        <ul>
          <li>A section that stays open produces no event, so alerts need no cooldown and cannot repeat.</li>
          <li>
            The open set lives in the database (rows with <code>closed_at IS NULL</code>, enforced by a
            partial unique index), so a restart resumes instead of re-alerting.
          </li>
          <li>
            Detection does not depend on the catalog. A section Rutgers opens before listing it is recorded
            and alerted like any other; its name appears after the next catalog sync, every{" "}
            {rules.catalogRefreshHours} hours.
          </li>
        </ul>
        <details className="code-details">
          <summary>The loop in pseudocode</summary>
          <pre className="code">{`every ${pollSeconds} s, per active term:
  current  = fetch openSections.json
  previous = SELECT index FROM openings WHERE closed_at IS NULL
  opened   = current - previous
  closed   = previous - current
  if change_guard.holds(opened, closed): record poll "held"; stop
  INSERT INTO openings (index, opened_at, open_detected_after) ...  -- opened
  UPDATE openings SET closed_at, close_detected_after ...         -- closed
  INSERT INTO alerts SELECT watch, opening ... ON CONFLICT DO NOTHING
  INSERT INTO polls (status = 'ok', counts, fingerprint) ...
  NOTIFY alerts                                                   -- one transaction`}</pre>
        </details>
      </Section>

      <Section
        id="guard"
        why="Rutgers sometimes serves an out-of-date list. Taken at face value, one would close and reopen thousands of sections and alert everyone watching them."
      >
        <ol className="incident">
          <li>
            <time dateTime="2026-10-21">21 Oct 2026</time>
            <div>
              <strong>Found in the first live run.</strong> At 18:02, 18:17 and 18:32, 4,308 sections
              vanished and 19 long-closed ones reappeared, each time for about a minute. Sampling every 3
              seconds showed why: four servers sit behind Rutgers&apos; load balancer, and whichever one
              rebuilds its cache right after Rutgers&apos; 15-minute refresh serves an incomplete list. The
              first guard held big changes for 2 minutes.
            </div>
          </li>
          <li>
            <time dateTime="2026-11-22">Nov to Dec</time>
            <div>
              <strong>It happens all day.</strong> Over two weeks the guard held 1,159 stale lists, about 45
              a day per term, at :02, :17, :32 and :47 past the hour. Nearly all lasted 30 to 60 seconds. A
              normal check changes at most a few dozen sections.
            </div>
          </li>
          <li data-tone="bad">
            <time dateTime="2026-12-05">20 Nov, 5 Dec</time>
            <div>
              <strong>Two got through.</strong> A stale list lasted about 3 minutes, outlasted the 2-minute
              hold, and was recorded as about 3,700 sections closing and reopening. The Live page showed
              3,754 openings in 24 hours instead of about 105.
            </div>
          </li>
          <li>
            <time dateTime="2026-12-06">6 Dec, v3.9.1</time>
            <div>
              <strong>Fixed.</strong> The false closings and reopenings were removed from the history, and
              the hold went from 2 minutes to 10.
            </div>
          </li>
          <li>
            <time dateTime="2026-12-11">11 Dec, v3.11.0</time>
            <div>
              <strong>Restart-proof.</strong> Each check stores a fingerprint of its list, so a restart in the
              middle of a stale list picks up where the guard left off.
            </div>
          </li>
          <li data-tone="bad">
            <time dateTime="2026-12-16">16 to 24 Dec</time>
            <div>
              <strong>A small term slipped under.</strong> Winter had so few open sections left that its
              stale lists were missing only 39 to 47, under the 50 it took to hold a check. About 40 a day
              were recorded, faking some 1,700 openings a day. Nobody was watching a Winter section, so no
              false alerts went out. The minimum is now {rules.changeGuardMinimum}.
            </div>
          </li>
        </ol>
        <ChangeGuardDiagram config={meta} />
        <details className="code-details">
          <summary>Considered and set aside</summary>
          <ul>
            <li>
              <strong>Confirm on a second matching check.</strong> Stale lists repeat for a minute, so this
              accepts them.
            </li>
            <li>
              <strong>Re-fetch over a fresh connection for a second server&apos;s answer.</strong> It would
              fix the cause, but it adds requests to Rutgers during every episode, about 45 times a day. Kept
              in reserve if {wait} ever proves too short.
            </li>
          </ul>
        </details>
      </Section>

      <Section
        id="alerts"
        why="An alert is only useful if it arrives in seconds, exactly once, and never claims a seat that is already gone."
      >
        <AlertFlow />
        <ul>
          <li>
            The sender holds no transaction while it talks to Discord and sends up to 10 DMs at a time, so a
            popular section opening for hundreds of watchers takes seconds, within Discord&apos;s rate limits.
          </li>
          <li>
            Delivery is at least once: if the process dies mid-send, the lease runs out and the alert goes
            again. The unique key keeps that to one alert per opening.
          </li>
          <li>
            A retry whose seat has already closed is dropped, and a sent DM is edited to say the seat closed
            again and loses its Register button.
          </li>
          <li>
            Removing a watch or a person unlinks their alerts instead of deleting them, so delivery counts and
            speed stay accurate without keeping anyone&apos;s identity.
          </li>
        </ul>
      </Section>

      <Section
        id="bot"
        why="The bot is the product: everything a student does happens in one Discord server, with replies only they can see."
      >
        <ul>
          <li>
            <code>/snipe</code> (autocomplete by index, course code or title), <code>/check</code>,{" "}
            <code>/remove</code>, <code>/clear</code>, <code>/forgetme</code>, <code>/lastopen</code>,{" "}
            <code>/course</code>, <code>/status</code> and <code>/help</code>.
          </li>
          <li>
            Limits live in one watch service: {rules.watchLimit} sections per person per term, no duplicates,
            and Discord accounts under {rules.minAccountAgeDays} days old cannot add watches. Adding locks the
            person&apos;s row, so simultaneous commands cannot slip past the limit.
          </li>
          <li>
            Your first <code>/snipe</code> sends a short DM, so closed DMs show up right away instead of when a
            seat opens, and <code>/check</code> has a button that sends a test alert.
          </li>
          <li>
            Alert buttons carry the watch and alert in their IDs, so they keep working after a restart.
            Someone who leaves the server keeps their watches but gets no alerts until they use a command
            again.
          </li>
          <li>
            It works in one server only: commands are registered there, and it leaves any other server it is
            added to. Channels and permissions are applied from code. <code>#live-openings</code> logs every
            opening, <code>#status</code> is one message the bot keeps current, and warnings go to a private{" "}
            <code>#admin-log</code>.
          </li>
        </ul>
      </Section>

      <Section
        id="staying-up"
        why="It runs on a free VM with nobody watching it full time, so it has to notice its own problems and cap its own costs."
      >
        {stats.data?.uptime24h != null ? (
          <p>
            In the last 24 hours, <strong>{formatPercent(stats.data.uptime24h)}</strong> of minutes had a
            successful check.
          </p>
        ) : null}
        <ul>
          <li>
            <strong>Self-healing.</strong> Each background job restarts after a crash, the alert listener
            reconnects after a database restart, and if checks keep failing the service restarts rather than
            run half-broken.
          </li>
          <li>
            <strong>Watched from outside.</strong> <code>/api/health</code> reports alerts waiting and for how
            long. A scheduled job checks it every 30 minutes and emails when data is stale or alerts have been
            stuck for over 5 minutes. Undeliverable alerts are posted to <code>#admin-log</code>.
          </li>
          <li>
            <strong>Backed up twice.</strong> A nightly database dump stays 14 days on the server and is copied
            to Cloud Storage: every night for 30 days and one a month indefinitely. The upload account cannot
            delete dumps. Each term&apos;s openings are also exported nightly as CSV and JSON.
          </li>
          <li>
            <strong>Cost-capped.</strong> A $1 budget alerts by email, and at $0.75 a function stops the VM.
            Outbound traffic is capped at 2 Mbit/s, so even a traffic spike costs cents.
          </li>
        </ul>
      </Section>

      <Section
        id="data"
        why="Every opening is kept with the window it happened in, so the history is exact where it can be and says so where it cannot."
      >
        <TimingDiagram />
        <details className="code-details">
          <summary>How each number on the site is computed</summary>
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>How it is computed</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Openings, 24 hours</td>
                <td>
                  Count of observed openings with <code>opened_at</code> in the last 24 hours
                </td>
              </tr>
              <tr>
                <td>Typically open for</td>
                <td>
                  <code>percentile_cont(0.5)</code> of open duration over 30 days, precise rows only
                </td>
              </tr>
              <tr>
                <td>Gone within 1, 5 and 30 minutes</td>
                <td>Share of precisely timed openings that closed within each limit, of those whose outcome is known</td>
              </tr>
              <tr>
                <td>When seats open</td>
                <td>Openings grouped by weekday and hour in America/New_York</td>
              </tr>
              <tr>
                <td>Most contested</td>
                <td>
                  Sections by number of openings, and by median open time among those with at least three
                  timed closures
                </td>
              </tr>
              <tr>
                <td>Uptime</td>
                <td>Share of minutes with at least one successful check</td>
              </tr>
              <tr>
                <td>Check to DM</td>
                <td>
                  Median of <code>sent_at − opened_at</code> over 7 days: the bot&apos;s own delay after the
                  check that saw the seat open
                </td>
              </tr>
            </tbody>
          </table>
        </details>
        <details className="code-details">
          <summary>The tables, and how long each row is kept</summary>
          <DataModel config={meta} />
        </details>
      </Section>

      <Section
        id="search"
        why="Search has to feel instant on a phone, across thousands of sections, without a search server."
      >
        <p>
          The campus catalog
          {nb ? (
            <>
              {" "}
              ({formatCount(nb.sections)} sections in {formatCount(nb.courses)} courses for {info?.name ?? "this term"}{" "}
              New Brunswick)
            </>
          ) : null}{" "}
          is downloaded once, gzipped and cached by ETag, and indexed once: each course gets lowercase title,
          code, instructor and department strings, which takes about 12 ms. Every keystroke then scores every
          course in memory in 0.4 to 3 ms (measured on a laptop), and React renders only the current page of
          20 courses.
        </p>
        <details className="code-details">
          <summary>How results are ranked</summary>
          <ol>
            <li>
              <strong>Tokenize</strong> the query on whitespace and drop stopwords such as &quot;to&quot; and
              &quot;the&quot;.
            </li>
            <li>
              <strong>Expand abbreviations</strong> in titles: Rutgers writes &quot;MICROBIOL HLTH SCI&quot;, so
              the indexed title also contains &quot;microbiology health science&quot;.
            </li>
            <li>
              <strong>Score each term</strong> against each field and keep the best: exact index 1000, course
              code 60, word start in the title 40, instructor 30, inside a title word 22, department 12. A
              course matching every term scores double.
            </li>
            <li>
              <strong>Order close results</strong> with small bonuses: the whole query as a phrase in the title
              (+50), undergraduate level (+8), and more sections (up to +7).
            </li>
            <li>
              <strong>Match all terms first.</strong> If any course matches every term, partial matches are
              dropped. Only when none do are partial matches shown, which is how &quot;expository writing&quot;
              still finds COLLEGE WRITING.
            </li>
            <li>
              <strong>Filter.</strong> Course filters (subject, core code, level, credits) skip a course before
              it is scored; section filters (days, time, location, format, open now) then keep only the
              sections that match.
            </li>
          </ol>
          <p>
            It is substring matching, not regular expressions. The one regex, <code>\bterm</code>, only decides
            whether a match starts a word (&quot;chem&quot; in &quot;organic chemistry&quot;, 40) or sits inside
            one (&quot;biochemistry&quot;, 22).
          </p>
        </details>
        <details className="code-details">
          <summary>The Discord preview beside the results</summary>
          <p>
            It runs the same commands as the bot against live data, in the browser, so visitors can try it
            before joining. State is a reducer over watches and messages, saved to sessionStorage so it
            survives a reload and disappears when the tab closes. Replies are stored as data, not markup, and
            rendered as Discord embeds. While the tab is open, each watched term&apos;s open set is polled with
            the same cached query the pages use; a watched section going from closed to open produces the same
            direct message the bot sends.
          </p>
        </details>
      </Section>

      <Section
        id="api"
        why="The API is public and read-only. Every response carries a cache time, so the CDN answers most requests and visitor traffic barely reaches the VM."
      >
        <div className="wide-table">
          <table>
            <thead>
              <tr>
                <th>Endpoint</th>
                <th>Cache</th>
              </tr>
            </thead>
            <tbody>
              {API.map(([endpoint, cache]) => (
                <tr key={endpoint}>
                  <td>
                    <code>{endpoint}</code>
                  </td>
                  <td>{cache}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Responses are gzipped and validated by Pydantic models. The OpenAPI reference is at{" "}
          <a href="/api/docs">/api/docs</a>.
        </p>
      </Section>

      <Section id="stack" why="Widely used, well-documented tools, tested against the real database.">
        <ul>
          <li>Python 3.12, asyncio, FastAPI, httpx, SQLAlchemy 2 (async), Alembic, PostgreSQL 17, discord.py 2</li>
          <li>React 19, TypeScript, Vite, TanStack Query (polling and caching), React Router</li>
          <li>Docker Compose: the same stack runs locally and on the server, behind Caddy</li>
          <li>
            pytest against a real PostgreSQL database, including replays of stale lists, concurrent
            watch limits and alert retries; Vitest and Testing Library for the website. GitHub Actions runs
            lint, types, tests, a migration drift check and a Docker build on every pull request.
          </li>
        </ul>
        <p>
          Source on <a href={GITHUB_URL}>GitHub</a>. Every release is in the{" "}
          <a href={`${GITHUB_URL}/blob/main/CHANGELOG.md`}>changelog</a>.
        </p>
      </Section>
    </div>
  );
}

const API: [string, string][] = [
  ["GET /api/v1/meta", "4 s"],
  ["GET /api/v1/stats, /terms/:term/stats", "10 s"],
  ["GET /api/v1/terms/:term/open, /events", "10 s"],
  ["GET /api/v1/terms/:term/history, /sections/:index", "60 s"],
  ["GET /api/v1/terms/:term/catalogs/:campus", "5 min browser, 1 h CDN, ETag"],
  ["GET /api/v1/terms/:term/insights, /insights/contested", "2 min browser, 5 min CDN; a finished term 1 day and 7 days"],
  ["GET /api/health", "Not cached: database reachable, alerts waiting and for how long"],
];
