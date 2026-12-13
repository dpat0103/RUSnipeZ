import type { ReactNode } from "react";

/** "…" while a live figure loads, "—" when there is none to show. */
export function live<T>(value: T | null | undefined, show: (value: T) => ReactNode, loading: boolean): ReactNode {
  if (value != null) return show(value);
  return loading ? "…" : "—";
}
