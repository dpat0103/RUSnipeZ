import { useEffect, useRef, type ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { useContested, useInsights, useStats } from "../../api/hooks";
import type { Meta } from "../../api/types";
import { DiscordCta } from "../../components/DiscordCta";
import { Glossary } from "../../components/Glossary";
import { WeekHeatmap } from "../../components/InsightCharts";
import { DISCORD_INVITE } from "../../lib/config";
import { duration, formatCount, formatPercent, nameCase, plural } from "../../lib/format";
import { useTerm } from "../../lib/hooks";
import { live } from "./live";
import { Figures } from "./parts";
import { Story } from "./Story";

const MOST_OPENED = { period: "day", span: "term", campus: "", subject: "" } as const;

/** For students and anyone else: what it does, why, and where to start. */
export function Overview({ meta }: { meta: Meta }) {
  // Every figure is for the term picked in the header, the same numbers the
  // Live and Insights pages show for it.
  const { term, info } = useTerm();
  const stats = useStats(term, term !== undefined);
  const insights = useInsights(term, "day");
  const contested = useContested(term, MOST_OPENED);
  const overall = insights.data?.overall;
  const fiveMinutes = overall?.goneWithin.find((g) => g.seconds === 300)?.share;
  const speed = stats.data?.medianAlertSeconds7d;
  const example = contested.data?.mostOpenings[0];
  const grid = insights.data?.openingsByWeekdayHour;
  const hasPattern = grid?.some((row) => row.some((count) => count > 0)) ?? false;
  const termName = info?.name ?? "this term";
  const { pollSeconds, rules } = meta;
  // Links keep a picked term; the default term needs no parameter.
  const termParam = term && term !== meta.defaultTerm ? `term=${term}` : "";

  return (
    <>
      <p className="lead">
        RU SnipeZ watches every Rutgers course section and sends you a Discord message the moment a seat
        opens in one you need. It is free, and it never asks for your NetID.
      </p>

      <Figures
        items={[
          {
            value: live(stats.data?.openingsTotal, formatCount, stats.isPending),
            label: `times a full section opened in ${termName}`,
            why: "Full is not final. Seats free up all term as students drop and swap.",
          },
          {
            value: live(fiveMinutes, formatPercent, insights.isPending),
            label: "of those seats were taken within 5 minutes",
            why: "Too fast to catch by refreshing WebReg every so often.",
          },
          {
            value: `${pollSeconds} s`,
            label: "between checks",
            why: "As often as Rutgers updates its list. Checking faster returns the same answer.",
          },
          {
            value: live(speed, (s) => `${s.toFixed(1)} s`, stats.isPending),
            label: "from a check to your DM",
            why: "The median over the last 7 days.",
          },
        ]}
      />

      <h2>Why it exists</h2>
      <p>
        Popular sections fill in the first hours of registration, and most have no waitlist. When someone
        drops, WebReg gives the seat to whoever registers first, and nothing tells you it happened. So
        students refresh the same index by hand, sometimes for days.
      </p>
      {example ? (
        <aside className="example" aria-label="A real section">
          <span className="example-tag">The most-opened section of {termName}</span>
          <p>
            <strong>
              {example.courseCode} {example.courseTitle ? nameCase(example.courseTitle) : ""}, section{" "}
              {example.sectionNumber}
            </strong>{" "}
            opened <strong>{plural(example.openings, "time")}</strong>
            {example.medianOpenSeconds != null ? (
              <>
                , and a freed seat lasted a median of <strong>{duration(example.medianOpenSeconds)}</strong>{" "}
                before someone took it
              </>
            ) : null}
            .
          </p>
          <Link to={`/search?q=${example.index}${termParam ? `&${termParam}` : ""}`}>See its history</Link>
        </aside>
      ) : null}

      <h2>From an open seat to your DM</h2>
      <ol className="flow">
        <li>
          <strong>Check</strong>
          <span>
            Every {pollSeconds} seconds, RU SnipeZ asks Rutgers which sections are open. One request per
            term covers every campus and every student.
          </span>
        </li>
        <li>
          <strong>Spot</strong>
          <span>
            A section that was full on the last check and open on this one just opened. One opening means
            one alert, however long the seat stays open.
          </span>
        </li>
        <li>
          <strong>Double-check</strong>
          <span>
            Several times an hour Rutgers serves an outdated list. A change to thousands of sections at
            once waits {duration(rules.changeGuardSeconds)} before it counts, so it never becomes a false
            alert.
          </span>
        </li>
        <li>
          <strong>Alert</strong>
          <span>
            Everyone watching gets a DM with a Register link that has the index filled in. You sign in to
            WebReg yourself.
          </span>
        </li>
      </ol>

      <h2>Three ways to use it</h2>
      <div className="cards ways">
        <WayCard
          title="The Discord bot"
          when="A section you need is full."
          to={DISCORD_INVITE}
          action="Join the Discord"
        >
          <code>/snipe</code> its index, up to {rules.watchLimit} sections a term. The alert has Register,
          Snooze 1h, Stop watching and I got in buttons.
        </WayCard>
        <WayCard title="Search" when="You are choosing which section to wait for." to="/search" action="Search courses">
          Every course and section with live status, when each was last open and how often it opens. Try
          the bot&apos;s commands in the preview beside the results.
        </WayCard>
        <WayCard title="Insights" when="You want the bigger picture." to="/insights" action="Open Insights">
          When seats open by weekday and hour, how long they last, and the most contested sections and
          courses, for this term and past ones.
        </WayCard>
      </div>

      {grid && hasPattern ? (
        <>
          <h2>When seats open</h2>
          <p>
            Every opening is kept with the time it happened, so the history shows how registration moves.
            Here is {termName} by weekday and hour, Eastern time.
          </p>
          <WeekHeatmap grid={grid} />
          <p>
            <Link to={`/insights${termParam ? `?${termParam}` : ""}`}>More on the Insights page</Link>
          </p>
        </>
      ) : null}

      <h2>How it started</h2>
      <p>
        RU SnipeZ began in 2023 as a Discord bot for a student community. The idea has not changed: watch
        the section, message the student. Nearly everything underneath it has.
      </p>
      <Story sections={stats.data?.sectionsTracked} pollSeconds={pollSeconds} />

      <h2>Ground rules</h2>
      <ul className="ground-rules">
        <li>
          <strong>No NetID, no password.</strong> RU SnipeZ never asks for either and never registers for
          anyone.
        </li>
        <li>
          <strong>Free for Rutgers students.</strong> Everything runs in one Discord server.
        </li>
        <li>
          <strong>Honest times.</strong> Each opening is timed to the check that saw it. After a gap in
          checks the time is marked ~ for approximate.
        </li>
        <li>
          <strong>Light on Rutgers.</strong> One request per term every {pollSeconds} seconds, no matter
          how many people are watching.
        </li>
      </ul>

      <GlossarySection />

      <DiscordCta compact />
    </>
  );
}

function WayCard({
  title,
  when,
  to,
  action,
  children,
}: {
  title: string;
  when: string;
  to: string | undefined;
  action: string;
  children: ReactNode;
}) {
  const body = (
    <>
      <strong>{title}</strong>
      <span className="way-when">Use it when: {when}</span>
      <span>{children}</span>
      {to ? <span className="way-action">{action} →</span> : null}
    </>
  );
  if (!to) return <div className="card-link">{body}</div>;
  if (/^https?:/.test(to))
    return (
      <a className="card-link" href={to}>
        {body}
      </a>
    );
  return (
    <Link className="card-link" to={to}>
      {body}
    </Link>
  );
}

/** Folded away, but opened when a link asks for #glossary. */
function GlossarySection() {
  const { hash } = useLocation();
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (hash !== "#glossary" || !ref.current) return;
    ref.current.open = true;
    ref.current.scrollIntoView();
  }, [hash]);
  return (
    <details className="glossary-details" id="glossary" ref={ref}>
      <summary>
        <h2>Glossary</h2>
        <span>Rutgers shorthand on courses and sections: tags, codes and labels</span>
      </summary>
      <Glossary />
    </details>
  );
}
