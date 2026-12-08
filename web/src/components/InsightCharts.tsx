import { useState, type CSSProperties, type KeyboardEvent } from "react";
import type { GoneWithin, InsightBucket, InsightPeriod } from "../api/types";
import { duration, formatCount, formatPercent, hourLabel, periodLabel, plural } from "../lib/format";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Arrow keys move a highlighted index through a chart, so it works without a mouse. */
function useActive(count: number, initial: number) {
  const [active, setActive] = useState<number | null>(null);
  const current = active === null || active >= count ? initial : active;
  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -count, End: count }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    setActive(Math.min(count - 1, Math.max(0, current + step)));
  };
  return { current, setActive, onKeyDown };
}

// Daily bars beyond this are too thin to point at; older days stay in the table.
const MAX_BARS = 60;

/** Openings per period as bars, newest on the right, with a readout for the highlighted bar. */
export function BucketChart({ buckets, period }: { buckets: InsightBucket[]; period: InsightPeriod }) {
  const shown = buckets.slice(-MAX_BARS);
  const { current, setActive, onKeyDown } = useActive(shown.length, shown.length - 1);
  if (shown.length === 0) return <p className="empty">No checks recorded for this term yet.</p>;
  const max = Math.max(1, ...shown.map((b) => b.openings));
  const bucket = shown[current]!;
  return (
    <figure className="insight-chart">
      <p className="chart-readout" aria-live="polite">
        <strong>{periodLabel(bucket.start, period)}</strong>
        <span>{plural(bucket.openings, "opening")}</span>
        <span>
          {bucket.medianOpenSeconds == null
            ? "no timed closures"
            : `median open ≈ ${duration(bucket.medianOpenSeconds)}`}
        </span>
      </p>
      <div
        className="bucket-bars"
        role="img"
        tabIndex={0}
        aria-label={`Openings per ${period}, ${periodLabel(shown[0]!.start, period)} to ${periodLabel(bucket.start, period)}. Use the arrow keys to read each ${period}.`}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setActive(null)}
      >
        {shown.map((b, i) => (
          <span
            key={b.start}
            className="bucket-bar"
            data-active={i === current || undefined}
            onMouseEnter={() => setActive(i)}
            onClick={() => setActive(i)}
          >
            <span
              className="bucket-fill"
              data-empty={b.openings === 0 || undefined}
              style={{ height: `${b.openings === 0 ? 0 : Math.max(3, (b.openings / max) * 100)}%` }}
            />
          </span>
        ))}
      </div>
      <figcaption className="chart-axis">
        <span>{periodLabel(shown[0]!.start, period)}</span>
        <span>{formatCount(max)} max</span>
        <span>{periodLabel(shown[shown.length - 1]!.start, period)}</span>
      </figcaption>
      <details className="chart-table">
        <summary>Show as a table</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">{period === "day" ? "Day" : period === "week" ? "Week" : "Month"}</th>
              <th scope="col">Openings</th>
              <th scope="col">Median open</th>
            </tr>
          </thead>
          <tbody>
            {[...buckets].reverse().map((b) => (
              <tr key={b.start}>
                <th scope="row">{periodLabel(b.start, period)}</th>
                <td>{formatCount(b.openings)}</td>
                <td>{b.medianOpenSeconds == null ? "—" : duration(b.medianOpenSeconds)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

/** Weekday by hour, darker where more seats opened. */
export function WeekHeatmap({ grid }: { grid: number[][] }) {
  const cells = grid.flatMap((row, day) => row.map((count, hour) => ({ day, hour, count })));
  const total = cells.reduce((sum, c) => sum + c.count, 0);
  const peak = cells.reduce((best, c) => (c.count > best.count ? c : best), cells[0]!);
  const { current, setActive, onKeyDown } = useActive(cells.length, peak.day * 24 + peak.hour);
  if (total === 0) return <p className="empty">Not enough precisely timed openings yet.</p>;
  const max = peak.count;
  const cell = cells[current]!;
  const byDay = grid.map((row) => row.reduce((a, b) => a + b, 0));
  const byHour = Array.from({ length: 24 }, (_, h) => grid.reduce((sum, row) => sum + (row[h] ?? 0), 0));
  const busiestDay = byDay.indexOf(Math.max(...byDay));
  const busiestHour = byHour.indexOf(Math.max(...byHour));
  return (
    <figure className="insight-chart">
      <p className="chart-readout" aria-live="polite">
        <strong>
          {WEEKDAYS[cell.day]} {hourLabel(cell.hour)}
        </strong>
        <span>{plural(cell.count, "opening")}</span>
        <span>{formatPercent(cell.count / total)} of the term</span>
      </p>
      <div
        className="heatmap"
        role="img"
        tabIndex={0}
        aria-label={`Openings by weekday and hour, Eastern. Busiest day ${WEEKDAYS[busiestDay]}, busiest hour ${hourLabel(busiestHour)}. Use the arrow keys to read each hour.`}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setActive(null)}
      >
        {grid.map((row, day) => (
          <div className="heatmap-row" key={WEEKDAYS[day]}>
            <span className="heatmap-day">{WEEKDAYS[day]}</span>
            {row.map((count, hour) => (
              <span
                key={hour}
                className="heatmap-cell"
                data-active={day * 24 + hour === current || undefined}
                data-empty={count === 0 || undefined}
                style={{ "--level": `${Math.round(15 + (count / max) * 85)}%` } as CSSProperties}
                onMouseEnter={() => setActive(day * 24 + hour)}
                onClick={() => setActive(day * 24 + hour)}
              />
            ))}
          </div>
        ))}
      </div>
      <figcaption className="chart-axis heatmap-axis">
        <span>12 AM</span>
        <span>6 AM</span>
        <span>12 PM</span>
        <span>6 PM</span>
        <span>12 AM</span>
      </figcaption>
      <p className="chart-summary">
        Busiest day: <strong>{WEEKDAYS[busiestDay]}</strong> ({formatPercent(byDay[busiestDay]! / total)}).
        Busiest hour: <strong>{hourLabel(busiestHour)}</strong> ({formatPercent(byHour[busiestHour]! / total)}).
      </p>
      <details className="chart-table">
        <summary>Show as a table</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Hour</th>
                {WEEKDAYS.map((d) => (
                  <th scope="col" key={d}>
                    {d}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {byHour.map((_, hour) => (
                <tr key={hour}>
                  <th scope="row">{hourLabel(hour)}</th>
                  {grid.map((row, day) => (
                    <td key={day}>{formatCount(row[hour] ?? 0)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

const WITHIN_LABELS: Record<number, string> = { 60: "1 minute", 300: "5 minutes", 1800: "30 minutes" };

/** Share of seats gone within each threshold, as one-hue meters. */
export function GoneWithinMeters({ items }: { items: GoneWithin[] }) {
  return (
    <ul className="meters">
      {items.map((item) => (
        <li key={item.seconds}>
          <span className="meter-label">Gone within {WITHIN_LABELS[item.seconds] ?? duration(item.seconds)}</span>
          <span className="meter-value">{item.share == null ? "—" : formatPercent(item.share)}</span>
          <span className="meter-track" aria-hidden="true">
            <span className="meter-fill" style={{ width: `${(item.share ?? 0) * 100}%` }} />
          </span>
          <span className="meter-note">{plural(item.samples, "opening")} with a known outcome</span>
        </li>
      ))}
    </ul>
  );
}
