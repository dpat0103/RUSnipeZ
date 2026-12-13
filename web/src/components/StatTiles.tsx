import { useEffect, useState, type ReactNode } from "react";
import type { Stats } from "../api/types";
import { dateTime, duration, formatCount, plural } from "../lib/format";
import { STALE_AFTER_MS } from "../lib/config";

const DAY_MS = 24 * 3600_000;

function Count({ value }: { value: number }) {
  return <>{formatCount(value)}</>;
}

interface Tile {
  label: string;
  value: ReactNode;
  note: string;
  tone: "open" | "accent" | "warn" | "plain";
  /** What the number counts and its caveats, shown when the tile is pointed at, focused or tapped. */
  explain: string;
}

function InfoMark() {
  return (
    <svg className="tile-info" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d="M8 7v4.5M8 4.6v.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function StatTiles({ stats, now, pollSeconds, error = false }: {
  stats: Stats | undefined; now: number; pollSeconds: number; error?: boolean;
}) {
  // Until a full day has been tracked, say what the window really is.
  const young = stats?.trackingSince && now - Date.parse(stats.trackingSince) < DAY_MS;
  const since = young ? `since ${dateTime(stats.trackingSince!)}` : "in 24 hours";
  const median = stats?.medianOpenSeconds7d;
  const age = stats?.openObservedAt ? Math.max(0, now - Date.parse(stats.openObservedAt)) : null;
  const delayed = age !== null && age > STALE_AFTER_MS;
  const span = young ? "since tracking began" : "in the last 24 hours";
  // Escape hides an explanation until the pointer or focus leaves its tile.
  const [dismissed, setDismissed] = useState<string | null>(null);
  // A hovered tile doesn't have focus, so listen for its Escape on the window.
  const [hovered, setHovered] = useState<string | null>(null);
  useEffect(() => {
    if (!hovered) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDismissed(hovered);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hovered]);
  const tiles: Tile[] = [
    {
      label: delayed || error ? "Open at last update" : "Open right now",
      value: stats && (stats.openObservedAt ? <Count value={stats.openNow} /> : "—"),
      note: "sections Rutgers marked open",
      tone: "open",
      explain:
        "Sections Rutgers lists as having a free seat, as of the latest accepted check. Rutgers reports " +
        "availability, not seat counts, and some open sections still need special permission. Can include " +
        "indexes Rutgers hasn't added to its catalog yet. If no update has been accepted for a few minutes, " +
        "this reads “Open at last update” until one is.",
    },
    {
      label: `Openings detected ${since}`,
      value: stats && <Count value={stats.openings24h} />,
      note: "section changes; repeats count",
      tone: "accent",
      explain:
        `Each time a section went from closed to open between two checks, ${span}. It counts section ` +
        "changes, not seats, so the same section can reopen more than once. Sections already open when " +
        "tracking began don't count.",
    },
    {
      label: "Median open duration",
      value: stats && (median == null ? "—" : `≈ ${duration(median)}`),
      note: median == null ? "no timed closures yet" : `${plural(stats!.medianOpenSamples7d, "completed interval")} · last 7 days`,
      tone: "warn",
      explain:
        "Half of recent openings closed again sooner than this. Uses openings that closed in the last 7 days, " +
        `with the opening and the closing each caught by checks no more than ${pollSeconds * 3} seconds apart. ` +
        "Sections still open and long gaps in checks are left out, which can favor shorter times. A summary " +
        "of the past, not a forecast of how long your seat will last.",
    },
    {
      label: `Checks ${since}`,
      value: stats && (stats.checks24h === undefined ? "—" : <Count value={stats.checks24h} />),
      note: `this term · target ${formatCount(Math.round(86400 / pollSeconds))}/day · every ${pollSeconds}s`,
      tone: "plain",
      explain:
        `A check is one look at this term's open sections, every ${pollSeconds} seconds, ${span}. Failed ` +
        "responses don't count; responses whose suspicious changes were held back do.",
    },
    {
      label: "Sections tracked",
      value: stats && <Count value={stats.sectionsTracked} />,
      note: "in this term’s catalogs",
      tone: "plain",
      explain:
        "Every section in this term's Rutgers catalogs, across all campuses and off-campus locations. " +
        "Open sections can include indexes that aren't in the catalog yet.",
    },
  ];
  // Alerts sent appears once the bot has delivered something.
  if (stats && stats.alertsSentTotal > 0) {
    tiles.push({
      label: "Alerts sent",
      value: <Count value={stats.alertsSentTotal} />,
      note: "Discord DMs to students",
      tone: "accent",
      explain: "Discord DMs RU SnipeZ has sent to students when a section they sniped opened.",
    });
  }
  return (
    <dl className="tiles" data-odd={tiles.length % 2 === 1 || undefined} aria-label="Selected term statistics">
      {tiles.map((tile) => (
        <div
          className="tile tile-explained"
          data-tone={tile.tone}
          data-dismissed={dismissed === tile.label || undefined}
          key={tile.label}
          tabIndex={0}
          onKeyDown={(e) => e.key === "Escape" && setDismissed(tile.label)}
          onMouseEnter={() => setHovered(tile.label)}
          onMouseLeave={() => {
            setHovered(null);
            setDismissed(null);
          }}
          onBlur={() => setDismissed(null)}
        >
          <dt>
            {tile.label}
            <InfoMark />
          </dt>
          <dd>{tile.value ?? (error ? "—" : <span className="skeleton-text" aria-label="Loading" />)}</dd>
          <dd className="tile-note">{tile.note}</dd>
          <dd className="tile-explain">
            {tile.explain}
          </dd>
        </div>
      ))}
    </dl>
  );
}
