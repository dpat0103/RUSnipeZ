import { useEffect, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router";
import { useMeta, useStats } from "../api/hooks";
import type { Meta } from "../api/types";
import {
  AlertFlow,
  ArchitectureDiagram,
  ChangeGuardDiagram,
  DataModel,
  PollCycle,
  TimingDiagram,
} from "../components/Diagrams";
import { GITHUB_URL } from "../lib/config";
import { duration, formatCount } from "../lib/format";
import { useTerm } from "../lib/hooks";
import { Overview } from "./how/Overview";

const VIEWS = [
  ["overview", "Overview"],
  ["engineering", "Engineering"],
] as const;
type View = (typeof VIEWS)[number][0];

export function HowPage() {
  const [params, setParams] = useSearchParams();
  const meta = useMeta().data;
  const { hash } = useLocation();
  // Links to a heading arrive before the page has the data to render it.
  const ready = Boolean(meta?.rules);
  useEffect(() => {
    if (ready && hash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash, ready]);
  const view: View = params.get("view") === "engineering" ? "engineering" : "overview";
  const select = (next: View) =>
    setParams(
      (current) => {
        const updated = new URLSearchParams(current);
        if (next === "overview") updated.delete("view");
        else updated.set("view", next);
        return updated;
      },
      { replace: true },
    );

  return (
    <article className="prose prose-wide">
      <h1>How it works</h1>
      <div className="tabs" role="tablist" aria-label="Audience">
        {VIEWS.map(([value, label]) => (
          <button
            key={value}
            role="tab"
            id={`tab-${value}`}
            aria-selected={view === value}
            aria-controls={`panel-${value}`}
            className="tab"
            onClick={() => select(value)}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${view}`} aria-labelledby={`tab-${view}`}>
        {/* Settings the page quotes come from the service, never from copies typed in here.
            An older service without `rules` gets the same wait as a slow load. */}
        {!meta?.rules ? (
          <p className="lead">Loading…</p>
        ) : view === "overview" ? (
          <Overview meta={meta} />
        ) : (
          <Engineering meta={meta} />
        )}
      </div>
    </article>
  );
}

function Numbers({ items }: { items: [ReactNode, string][] }) {
  return (
    <dl className="numbers">
      {items.map(([value, label]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Engineering({ meta }: { meta: Meta }) {
  const { term, info } = useTerm();
  const speed = useStats(term, term !== undefined).data?.medianAlertSeconds7d;
  const nb = info?.catalogs.find((c) => c.campus === "NB");
  const { pollSeconds, rules } = meta;
  return (
    <>
      <p className="lead">
        One Python service polls Rutgers, detects changes, stores them in PostgreSQL, delivers Discord
        alerts and serves a read-only API. The bot runs inside that process; this website reads the API.
      </p>

      <Numbers
        items={[
          [info ? formatCount(info.openCount) : "…", "open indexes in the last check"],
          [`${pollSeconds} s`, "check cadence, Rutgers' cache floor"],
          [duration(rules.changeGuardSeconds), "change guard hold"],
          [speed != null ? `${speed.toFixed(1)} s` : "~1 s", "check to Discord DM, median"],
          ["0.4–3 ms", "per search keystroke"],
        ]}
      />

      <h2>Architecture</h2>
      <ArchitectureDiagram config={meta} />

      <h2>Detecting an opening</h2>
      <p>
        <code>openSections.json</code> returns every open index in a term for the whole university
        {info ? <> ({formatCount(info.openCount)} five-digit strings in the last check)</> : null}.
        Detection is a set difference against the stored open set:
      </p>
      <PollCycle config={meta} />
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
  INSERT INTO polls (status = 'ok', counts) ...
  NOTIFY alerts                                                   -- one transaction`}</pre>
      </details>
      <ul>
        <li>
          A section that stays open produces no event, so alerts need no cooldown and cannot repeat.
        </li>
        <li>
          Detection does not depend on the catalog. A section Rutgers opens before listing it is
          recorded and alerted like any other; its name appears after the next catalog sync.
        </li>
        <li>
          The open set lives in the database (rows with <code>closed_at IS NULL</code>, enforced by a
          partial unique index), so a restart resumes instead of re-alerting.
        </li>
        <li>
          Rutgers caches the endpoint for 30 seconds. Polling faster cannot return newer data, so
          30 seconds is the floor for any tool.
        </li>
      </ul>

      <h2>The change guard</h2>
      <p>
        Rutgers&apos; endpoint sits behind a load balancer with four servers. Rutgers refreshes the
        data every 15 minutes, and whichever server rebuilds its cache right after the refresh serves
        an incomplete list for a while. In our first live run it appeared at 18:02, 18:17 and 18:32:
        4,308 sections vanished and 19 long-closed ones reappeared.
      </p>
      <ChangeGuardDiagram config={meta} />
      <p>
        It keeps happening: about 45 times a day per term, clustered at :02, :17, :32 and :47 past the
        hour Eastern, nearly all 30 to 60 seconds long. The guard first waited 2 minutes. On 20
        November and 5 December a stale list lasted about 3 minutes, got through, and was recorded as
        about 3,700 sections closing and reopening. Both were removed from the history, the wait
        is now {duration(rules.changeGuardSeconds)}, and since v3.11 the guard&apos;s state survives a restart. No genuine
        change that large has been seen; a normal check changes at most a few dozen sections.
      </p>

      <h2>Delivering alerts</h2>
      <AlertFlow />
      <ul>
        <li>
          The dispatcher sends with no transaction open and up to 10 DMs at a time, so a popular
          section opening for hundreds of watchers takes seconds, within Discord&apos;s rate limits.
        </li>
        <li>
          Delivery is at least once: if the process dies mid-send, the lease runs out and the alert
          goes again. The unique key keeps that to one alert per opening.
        </li>
        <li>
          Removing a watch or a person unlinks their alerts instead of deleting them, so delivery
          counts and speed stay accurate without keeping anyone&apos;s identity.
        </li>
      </ul>

      <h2>The Discord bot</h2>
      <ul>
        <li>
          <code>/snipe</code> (autocomplete by index, course code or title), <code>/check</code>,{" "}
          <code>/remove</code>, <code>/clear</code>, <code>/lastopen</code>, <code>/course</code>,{" "}
          <code>/status</code> and <code>/help</code>. Replies are visible only to the person who ran
          the command.
        </li>
        <li>
          Limits live in one watch service: {rules.watchLimit} sections per person per term, no
          duplicates, and Discord accounts under {rules.minAccountAgeDays} days old cannot add watches. Adding locks the person&apos;s row, so
          simultaneous commands cannot slip past the limit.
        </li>
        <li>Alert buttons carry the watch and alert in their IDs, so they keep working after a restart.</li>
        <li>
          Your first <code>/snipe</code> sends a short DM, so closed DMs show up right away instead of
          when a seat opens, and <code>/check</code> has a button that sends a test alert.
        </li>
        <li>
          Someone who leaves the server keeps their watches but gets no alerts until they use a
          command again.
        </li>
        <li>
          It works in one server only: commands are registered there, and it leaves any other server
          it is added to. The server&apos;s channels and permissions are applied from code.
        </li>
        <li>
          <code>#live-openings</code> logs every section as it opens, <code>#status</code> is one
          message the bot keeps current, and warnings go to a private <code>#admin-log</code>.
        </li>
      </ul>

      <h2>Timing and history</h2>
      <TimingDiagram />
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
            <td>Count of observed openings with <code>opened_at</code> in the last 24 hours</td>
          </tr>
          <tr>
            <td>Typically open for</td>
            <td>
              <code>percentile_cont(0.5)</code> of open duration over 30 days, precise rows only
            </td>
          </tr>
          <tr>
            <td>When it opens</td>
            <td>Openings grouped by hour of day in America/New_York</td>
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
          <tr>
            <td>Alerts sent, got in</td>
            <td>
              Delivered alerts, and alerts answered with <strong>I got in</strong>
            </td>
          </tr>
        </tbody>
      </table>

      <h2>Data model</h2>
      <DataModel config={meta} />

      <h2>Search</h2>
      <p>
        Search runs in the browser. The campus catalog
        {nb ? (
          <>
            {" "}
            ({formatCount(nb.sections)} sections in {formatCount(nb.courses)} courses for {info?.name ?? "this term"} New
            Brunswick)
          </>
        ) : null}{" "}
        is downloaded once, gzipped and cached by ETag, and indexed once: each course gets lowercase
        title, code, instructor and department strings, which takes about 12 ms. Every keystroke then
        scores every course in memory in 0.4 to 3 ms (measured on a laptop), and React renders only
        the current page of 20 courses. Course filters (subject, core code, level, credits) skip a
        course before it is scored; section filters (days, time, location, format, open now) then
        keep only the sections that match.
      </p>
      <ol>
        <li>
          <strong>Tokenize</strong> the query on whitespace and drop stopwords such as
          &quot;to&quot; and &quot;the&quot;.
        </li>
        <li>
          <strong>Expand abbreviations</strong> in titles: Rutgers writes &quot;MICROBIOL HLTH
          SCI&quot;, so the indexed title also contains &quot;microbiology health science&quot;.
        </li>
        <li>
          <strong>Score each term</strong> against each field and keep the best: exact index 1000,
          course code 60, word start in the title 40, instructor 30, inside a title word 22,
          department 12. A course matching every term scores double.
        </li>
        <li>
          <strong>Order close results</strong> with small bonuses: the whole query as a phrase in
          the title (+50), undergraduate level (+8), and more sections (up to +7).
        </li>
        <li>
          <strong>Match all terms first.</strong> If any course matches every term, partial matches
          are dropped. Only when none do are partial matches shown, which is how
          &quot;expository writing&quot; still finds COLLEGE WRITING.
        </li>
      </ol>
      <p>
        It is substring matching, not regular expressions. The one regex,{" "}
        <code>\bterm</code>, only decides whether a match starts a word (&quot;chem&quot; in
        &quot;organic chemistry&quot;, 40) or sits inside one (&quot;biochemistry&quot;, 22).
        Running it client-side means no server round trip per keystroke and no search
        infrastructure to host.
      </p>

      <h2>Discord preview</h2>
      <p>
        The panel beside the search results runs the same commands as the bot against live data,
        in the browser, so visitors can try it before joining. State is a reducer over watches and messages, saved to sessionStorage so it
        survives a reload and disappears when the tab closes. Replies are stored as data, not
        markup, and rendered as Discord embeds. While the tab is open, each watched term&apos;s
        open set is polled with the same cached query the pages use; a watched section going from
        closed to open produces the same direct message the bot sends.
      </p>

      <h2>API</h2>
      <table>
        <thead>
          <tr>
            <th>Endpoint</th>
            <th>Cache</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>
              <code>GET /api/v1/meta</code>
            </td>
            <td>4 s</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/v1/stats</code>, <code>/terms/:term/stats</code>
            </td>
            <td>10 s</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/v1/terms/:term/open</code>, <code>/events</code>
            </td>
            <td>10 s</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/v1/terms/:term/history</code>, <code>/sections/:index</code>
            </td>
            <td>60 s</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/v1/terms/:term/catalogs/:campus</code>
            </td>
            <td>5 min browser, 1 h CDN, ETag</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/v1/terms/:term/insights</code>, <code>/insights/contested</code>
            </td>
            <td>2 min browser, 5 min CDN; a finished term 1 day and 7 days</td>
          </tr>
          <tr>
            <td>
              <code>GET /api/health</code>
            </td>
            <td>Not cached: database reachable, alerts waiting and for how long</td>
          </tr>
        </tbody>
      </table>
      <p>
        Responses are gzipped and validated by Pydantic models; the OpenAPI reference is at{" "}
        <a href="/api/docs">/api/docs</a>. Caching at the CDN means visitor traffic barely reaches
        the service.
      </p>

      <h2>Stack and testing</h2>
      <ul>
        <li>
          Python 3.12, asyncio, FastAPI, httpx, SQLAlchemy 2 (async), Alembic, PostgreSQL 17,
          discord.py 2
        </li>
        <li>React 19, TypeScript, Vite, TanStack Query (polling and caching), React Router</li>
        <li>Docker Compose: the same stack runs locally and on a server</li>
        <li>
          pytest against a real PostgreSQL database, including replays of the stale-snapshot
          incident, concurrent watch limits and alert retries; Vitest and Testing Library for the website; GitHub Actions runs lint, types,
          tests, a migration drift check and a Docker build
        </li>
      </ul>
      <p>
        Source on <a href={GITHUB_URL}>GitHub</a>.
      </p>
    </>
  );
}
