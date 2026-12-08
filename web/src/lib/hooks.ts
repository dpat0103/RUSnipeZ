import { useEffect, useState } from "react";
import { useLocation, useSearchParams } from "react-router";
import { serverNow } from "../api/client";
import { useMeta } from "../api/hooks";
import type { PastTerm, TermInfo } from "../api/types";

/** Pages that can show terms that are no longer checked. */
export const PAST_TERM_PAGES = new Set(["/insights"]);

/** Current time by the server's clock, refreshed on an interval, for "12s ago" labels. */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(serverNow);
  useEffect(() => {
    const timer = setInterval(() => setNow(serverNow()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

/**
 * The selected term lives in the URL (?term=12027) so every view is shareable.
 * An unknown or missing term falls back to the server's default. Past terms
 * count only on pages that can show them; elsewhere they fall back too.
 */
export function useTerm(): {
  term: string | undefined;
  info: TermInfo | undefined;
  terms: TermInfo[];
  pastTerms: PastTerm[];
  past: PastTerm | undefined;
  setTerm: (code: string) => void;
} {
  const { data } = useMeta();
  const [params, setParams] = useSearchParams();
  const { pathname } = useLocation();
  const terms = data?.terms ?? [];
  const pastTerms = PAST_TERM_PAGES.has(pathname) ? (data?.pastTerms ?? []) : [];
  const requested = params.get("term");
  const known = [...terms, ...pastTerms].some((t) => t.code === requested);
  const term = known ? requested! : data?.defaultTerm;

  const setTerm = (code: string) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (code === data?.defaultTerm) next.delete("term");
        else next.set("term", code);
        return next;
      },
      { replace: true },
    );

  return {
    term,
    info: terms.find((t) => t.code === term),
    terms,
    pastTerms,
    past: pastTerms.find((t) => t.code === term),
    setTerm,
  };
}
