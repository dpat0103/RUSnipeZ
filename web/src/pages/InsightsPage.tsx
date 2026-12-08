import { useSearchParams } from "react-router";
import { useInsights, useMeta } from "../api/hooks";
import type { InsightPeriod, Insights, PeriodSummary } from "../api/types";
import { Crosshair } from "../components/Crosshair";
import { ContestedPanel } from "../components/ContestedPanel";
import { BucketChart, GoneWithinMeters, WeekHeatmap } from "../components/InsightCharts";
import { dateTime, duration, formatCount, formatPercent, periodLabel, plural } from "../lib/format";
import { useTerm } from "../lib/hooks";

const PERIODS: [InsightPeriod, string][] = [
  ["day", "Day"],
  ["week", "Week"],
  ["month", "Month"],
];

const WORDS: Record<InsightPeriod, { current: string; previous: string; unit: string }> = {
  day: { current: "today", previous: "yesterday", unit: "day" },
  week: { current: "this week", previous: "last week", unit: "week" },
  month: { current: "this month", previous: "last month", unit: "month" },
};

function isPeriod(value: string | null): value is InsightPeriod {
  return value === "day" || value === "week" || value === "month";
}

/**
 * A period still in progress is only partly counted, so it is shown beside the
 * previous total rather than as a percentage change: "so far · 2,061 last week".
 * A finished term's last period is complete: "+12% vs the week before (41)".
 */
function comparison(
  current: number,
  previous: PeriodSummary | null,
  label: string,
  unit: string,
  inProgress: boolean,
): string {
  if (!previous) return inProgress ? `so far · the first ${unit} tracked` : `the first ${unit} tracked`;
  if (inProgress) return `so far · ${formatCount(previous.openings)} ${label}`;
  if (previous.openings === 0) return `none ${label}`;
  const change = (current - previous.openings) / previous.openings;
  const sign = change > 0 ? "+" : change < 0 ? "−" : "±";
  return `${sign}${Math.abs(Math.round(change * 100))}% vs ${label} (${formatCount(previous.openings)})`;
}

function Tiles({ data, period }: { data: Insights; period: InsightPeriod }) {
  const words = WORDS[period];
  const now = data.finished ? `last ${words.unit} tracked` : words.current;
  const before = data.finished ? `the ${words.unit} before` : words.previous;
  const { current } = data;
  const fiveMinutes = current.goneWithin.find((g) => g.seconds === 300);
  const tiles = [
    {
      label: `Openings ${now}`,
      value: formatCount(current.openings),
      note: comparison(current.openings, data.previous, before, words.unit, !data.finished),
      tone: "accent",
    },
    {
      label: `Median open time ${now}`,
      value: current.medianOpenSeconds == null ? "—" : `≈ ${duration(current.medianOpenSeconds)}`,
      note:
        current.medianOpenSeconds == null
          ? "no timed closures yet"
          : `middle half ${duration(current.openSecondsP25!)}–${duration(current.openSecondsP75!)} · ${plural(current.timedClosures, "closure")}`,
      tone: "warn",
    },
    {
      label: `Gone within 5 minutes ${now}`,
      value: fiveMinutes?.share == null ? "—" : formatPercent(fiveMinutes.share),
      note: fiveMinutes?.samples ? `of ${plural(fiveMinutes.samples, "timed opening")}` : "no timed openings yet",
      tone: "open",
    },
  ];
  return (
    <dl className="tiles tiles-three" aria-label="Selected period statistics">
      {tiles.map((tile) => (
        <div className="tile" data-tone={tile.tone} key={tile.label}>
          <dt>{tile.label}</dt>
          <dd>{tile.value}</dd>
          <dd className="tile-note">{tile.note}</dd>
        </div>
      ))}
    </dl>
  );
}

function Durations({ overall }: { overall: PeriodSummary }) {
  return (
    <div className="durations">
      <dl className="duration-figures">
        <div>
          <dt>Median</dt>
          <dd>{overall.medianOpenSeconds == null ? "—" : duration(overall.medianOpenSeconds)}</dd>
        </div>
        <div>
          <dt>Middle half</dt>
          <dd>
            {overall.openSecondsP25 == null
              ? "—"
              : `${duration(overall.openSecondsP25)} – ${duration(overall.openSecondsP75!)}`}
          </dd>
        </div>
        <div>
          <dt>Timed closures</dt>
          <dd>{formatCount(overall.timedClosures)}</dd>
        </div>
      </dl>
      <GoneWithinMeters items={overall.goneWithin} />
    </div>
  );
}

export function InsightsPage() {
  const { term, info, past } = useTerm();
  const meta = useMeta();
  const [params, setParams] = useSearchParams();
  const requested = params.get("period");
  const period: InsightPeriod = isPeriod(requested) ? requested : "day";
  const insights = useInsights(term, period);
  const name = info?.name ?? past?.name ?? term;
  const data = insights.data?.term === term && insights.data?.period === period ? insights.data : undefined;
  const pollSeconds = meta.data?.pollSeconds ?? 30;

  const choose = (value: InsightPeriod) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value === "day") next.delete("period");
        else next.set("period", value);
        return next;
      },
      { replace: true },
    );

  return (
    <>
      <section className="page-head">
        <h1>Insights{name ? ` · ${name}` : ""}</h1>
        <p className="lead">
          How often Rutgers sections open, how long the seats last, and when they tend to open, from
          every check since tracking began. Days are Eastern time.
        </p>
        {data?.finished && (
          <p className="finished-note" role="note">
            {name} is no longer being checked. Tracking ended {dateTime(data.asOf)}, so these numbers
            won&apos;t change.
          </p>
        )}
        <div className="tabs period-tabs" role="tablist" aria-label="Group by">
          {PERIODS.map(([value, label]) => (
            <button
              key={value}
              role="tab"
              className="tab"
              aria-selected={period === value}
              onClick={() => choose(value)}
            >
              {label}
            </button>
          ))}
        </div>
      </section>

      {insights.isError && !data ? (
        <p className="empty" role="status">
          Insights are unavailable right now. Retrying automatically.
        </p>
      ) : !data ? (
        <div className="skeleton-list" aria-label="Loading" />
      ) : (
        <>
          <Tiles data={data} period={period} />
          <p className="caption">
            {name} only, all campuses
            {data.trackingSince && ` · ${plural(data.overall.openings, "opening")} since ${dateTime(data.trackingSince)}`}
            {` · as of ${dateTime(data.asOf)}`}.
          </p>

          <section className="panel" aria-labelledby="over-time-title">
            <div className="panel-head">
              <h2 id="over-time-title">
                <Crosshair className="title-mark" />
                Openings by {WORDS[period].unit}
              </h2>
              <span className="caption">
                {data.buckets.length > 0 && `Since ${periodLabel(data.buckets[0]!.start, period)}`}
              </span>
              <p className="panel-note">
                Each bar counts sections that went from closed to open. Point at, tap or arrow
                through a bar for its numbers.
              </p>
            </div>
            <div className="panel-body">
              <BucketChart buckets={data.buckets} period={period} />
            </div>
          </section>

          <div className="insight-grid">
            <section className="panel" aria-labelledby="duration-title">
              <div className="panel-head">
                <h2 id="duration-title">
                  <Crosshair className="title-mark" />
                  How long seats stay open
                </h2>
                <p className="panel-note">The whole term. Fast alerts matter when most seats are gone in minutes.</p>
              </div>
              <div className="panel-body">
                <Durations overall={data.overall} />
              </div>
            </section>

            <section className="panel" aria-labelledby="when-title">
              <div className="panel-head">
                <h2 id="when-title">
                  <Crosshair className="title-mark" />
                  When seats open
                </h2>
                <p className="panel-note">The whole term, by weekday and hour, Eastern time.</p>
              </div>
              <div className="panel-body">
                <WeekHeatmap grid={data.openingsByWeekdayHour} />
              </div>
            </section>
          </div>

          <ContestedPanel term={data.term} period={period} finished={data.finished} />

          <details className="metric-notes">
            <summary>What these numbers mean</summary>
            <p>
              An opening is a section going from closed to open between two checks; the same section
              can open many times. Sections already open when tracking began don&apos;t count.
              Rutgers reports availability, not seat counts.
            </p>
            <p>
              Open times use only openings and closings caught within {pollSeconds * 3} seconds of
              the previous check, so they are accurate to about {pollSeconds} seconds. Seats still
              open are left out of the median, which can favor shorter times. &quot;Gone within&quot;
              counts a seat still open, or seen open for longer than the limit, as staying; seats
              younger than the limit aren&apos;t counted yet.
            </p>
            <p>
              Weeks start on Monday. The current {WORDS[period].unit} is still in progress, so it is
              compared with a full {WORDS[period].unit}. The weekday and hour chart uses precisely
              timed openings only, so a backlog after a gap in checks doesn&apos;t pile onto one hour.
            </p>
          </details>
        </>
      )}
    </>
  );
}
