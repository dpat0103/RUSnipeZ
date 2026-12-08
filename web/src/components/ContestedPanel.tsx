import { Link, useSearchParams } from "react-router";
import { useContested } from "../api/hooks";
import type { Campus, ContestedCourse, ContestedSection, ContestedSpan, InsightPeriod } from "../api/types";
import { CAMPUSES, CAMPUS_NAMES } from "../lib/config";
import { duration, formatCount, nameCase } from "../lib/format";
import { Crosshair } from "./Crosshair";

const LISTS = [
  ["most", "Open most often"],
  ["fastest", "Fill fastest"],
  ["courses", "Courses"],
] as const;
type List = (typeof LISTS)[number][0];

const UNITS: Record<InsightPeriod, string> = { day: "Today", week: "This week", month: "This month" };

/** Sections and courses whose seats open most often or go fastest, filterable by campus and department. */
export function ContestedPanel({ term, period, finished }: { term: string; period: InsightPeriod; finished: boolean }) {
  const [params, setParams] = useSearchParams();
  const span: ContestedSpan = params.get("span") === "period" ? "period" : "term";
  const campus = (CAMPUSES as string[]).includes(params.get("campus") ?? "") ? (params.get("campus") as Campus) : "";
  const subject = /^\d{3}$/.test(params.get("dept") ?? "") ? params.get("dept")! : "";
  const list: List = LISTS.some(([value]) => value === params.get("list")) ? (params.get("list") as List) : "most";
  const contested = useContested(term, { period, span, campus, subject });
  const data = contested.data;

  const update = (changes: Record<string, string | null>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          if (value) next.set(key, value);
          else next.delete(key);
        }
        return next;
      },
      { replace: true },
    );

  const unit = finished ? `Last ${period} tracked` : UNITS[period];
  const searchLink = (row: ContestedSection) => {
    const query = new URLSearchParams({ q: row.index });
    if (row.campus !== "NB") query.set("campus", row.campus);
    const termParam = params.get("term");
    if (termParam) query.set("term", termParam);
    return `/search?${query}`;
  };

  return (
    <section className="panel" aria-labelledby="contested-title">
      <div className="panel-head">
        <h2 id="contested-title">
          <Crosshair className="title-mark" />
          Most contested
        </h2>
        <p className="panel-note">
          Sections that open again and again are ones students keep dropping and grabbing. &quot;Fill
          fastest&quot; ranks sections by median open time, among those with at least three timed closures.
        </p>
      </div>
      <div className="panel-body contested">
        <div className="contested-controls">
          <div className="segmented" role="group" aria-label="Time span">
            {(
              [
                ["term", "Whole term"],
                ["period", unit],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={span === value}
                onClick={() => update({ span: value === "term" ? null : value })}
              >
                {label}
              </button>
            ))}
          </div>
          <label className="contested-select">
            <span className="visually-hidden">Campus</span>
            <select value={campus} onChange={(e) => update({ campus: e.target.value || null })}>
              <option value="">All campuses</option>
              {CAMPUSES.map((code) => {
                const count = data?.campuses.find((c) => c.code === code)?.openings ?? 0;
                return (
                  <option key={code} value={code}>
                    {CAMPUS_NAMES[code]} ({formatCount(count)})
                  </option>
                );
              })}
            </select>
          </label>
          <label className="contested-select">
            <span className="visually-hidden">Department</span>
            <select value={subject} onChange={(e) => update({ dept: e.target.value || null })}>
              <option value="">All departments</option>
              {/* Keep the chosen department listed even when it has no openings now. */}
              {subject && !data?.subjects.some((s) => s.code === subject) && (
                <option value={subject}>{subject}</option>
              )}
              {data?.subjects.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.code} · {s.name ?? "Unknown"} ({formatCount(s.openings)})
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="tabs contested-tabs" role="tablist" aria-label="Ranking">
          {LISTS.map(([value, label]) => (
            <button
              key={value}
              role="tab"
              className="tab"
              aria-selected={list === value}
              onClick={() => update({ list: value === "most" ? null : value })}
            >
              {label}
            </button>
          ))}
        </div>

        {contested.isError && !data ? (
          <p className="empty">The rankings are unavailable right now. Retrying automatically.</p>
        ) : !data ? (
          <div className="skeleton-list" aria-label="Loading" />
        ) : list === "courses" ? (
          <CourseTable rows={data.courses} />
        ) : (
          <SectionTable rows={list === "most" ? data.mostOpenings : data.fastest} link={searchLink} fastest={list === "fastest"} />
        )}
      </div>
    </section>
  );
}

function Empty() {
  return <p className="empty">No openings match these filters yet.</p>;
}

function SectionTable({
  rows,
  link,
  fastest,
}: {
  rows: ContestedSection[];
  link: (row: ContestedSection) => string;
  fastest: boolean;
}) {
  if (rows.length === 0) return <Empty />;
  return (
    <ol className="rank-list">
      {rows.map((row, i) => (
        <li key={row.index}>
          <span className="rank">{i + 1}</span>
          <span className="rank-main">
            <Link to={link(row)} className="rank-title">
              {nameCase(row.courseTitle)}
            </Link>
            <span className="rank-meta">
              {row.courseCode} · Section {row.sectionNumber} · Index {row.index} · {CAMPUS_NAMES[row.campus] ?? row.campus}
            </span>
          </span>
          <span className="rank-figures">
            <strong>{fastest ? (row.medianOpenSeconds == null ? "—" : duration(row.medianOpenSeconds)) : formatCount(row.openings)}</strong>
            <span>
              {fastest
                ? `median open · ${formatCount(row.timedClosures)} timed`
                : `${row.openings === 1 ? "opening" : "openings"}${row.medianOpenSeconds == null ? "" : ` · median ${duration(row.medianOpenSeconds)}`}`}
            </span>
          </span>
        </li>
      ))}
    </ol>
  );
}

function CourseTable({ rows }: { rows: ContestedCourse[] }) {
  if (rows.length === 0) return <Empty />;
  return (
    <ol className="rank-list">
      {rows.map((row, i) => (
        <li key={row.courseCode}>
          <span className="rank">{i + 1}</span>
          <span className="rank-main">
            <span className="rank-title">{nameCase(row.courseTitle)}</span>
            <span className="rank-meta">
              {row.courseCode} · {formatCount(row.sections)} section{row.sections === 1 ? "" : "s"} opened
            </span>
          </span>
          <span className="rank-figures">
            <strong>{formatCount(row.openings)}</strong>
            <span>
              {row.openings === 1 ? "opening" : "openings"}
              {row.medianOpenSeconds == null ? "" : ` · median ${duration(row.medianOpenSeconds)}`}
            </span>
          </span>
        </li>
      ))}
    </ol>
  );
}
