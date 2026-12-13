import type { ReactNode } from "react";

export interface Figure {
  value: ReactNode;
  label: string;
  /** One line on why the number matters. */
  why?: ReactNode;
}

/** Headline numbers, each with what it counts and why it matters. */
export function Figures({ items }: { items: Figure[] }) {
  return (
    <dl className="figures">
      {items.map(({ value, label, why }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>
            <span className="figure-value">{value}</span>
            {why ? <span className="figure-why">{why}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}
