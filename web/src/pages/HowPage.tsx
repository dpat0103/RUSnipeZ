import { useEffect } from "react";
import { useLocation, useSearchParams } from "react-router";
import { useMeta } from "../api/hooks";
import { Engineering } from "./how/Engineering";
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
