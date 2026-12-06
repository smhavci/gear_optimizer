import type { ReactNode } from "react";
import "./Card.css";

interface CardProps {
  title: string;
  subtitle?: string;
  /** Shown at the right of the title, e.g. a legend. */
  aside?: ReactNode;
  children: ReactNode;
}

/** A titled panel: the unit every chart, map and table of the page sits in. */
export function Card({ title, subtitle, aside, children }: CardProps) {
  return (
    <section className="card">
      <header className="card-header">
        <div>
          <h2 className="card-title">{title}</h2>
          {subtitle !== undefined && <p className="card-subtitle">{subtitle}</p>}
        </div>
        {aside !== undefined && <div className="card-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

export interface LegendEntry {
  label: string;
  color: string;
  /** Lines are keyed with a stroke, filled marks with a box. */
  mark: "line" | "box";
}

/** Names the colours of a chart; always shown when a chart has two or more series. */
export function Legend({ entries }: { entries: LegendEntry[] }) {
  return (
    <ul className="legend">
      {entries.map((entry) => (
        <li key={entry.label} className="legend-entry">
          <span className={`legend-key legend-key-${entry.mark}`} style={{ background: entry.color }} />
          {entry.label}
        </li>
      ))}
    </ul>
  );
}
