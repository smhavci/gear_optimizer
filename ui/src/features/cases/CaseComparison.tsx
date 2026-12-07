import type { PlannedCase, Route, VehicleRouteResult } from "../../data/resultsSchema";
import { Card } from "../../shared/Card";
import { duration, litresPer100Km, percent, savingPercent } from "../../shared/format";
import { describeCase } from "../results/plannedCases";
import "./CaseComparison.css";

interface CaseComparisonProps {
  result: VehicleRouteResult;
  mainCase: PlannedCase;
  route: Route;
}

interface CaseRow {
  key: string;
  label: string;
  isMain: boolean;
  litresPer100Km: number;
  saving: number;
  minutes: number;
  /** Only on the rush-hour road: the saving if the engine were also switched off at stops longer than 10 s. */
  savingEngineOff: number | null;
}

/** How the saving of the chosen vehicle changes with what the car is allowed to do and to know. */
export function CaseComparison({ result, mainCase, route }: CaseComparisonProps) {
  const today = result.today.litresPer100Km;
  const rows: CaseRow[] = [
    {
      key: "gears",
      label: "Same speed as today, better gears only",
      isMain: false,
      litresPer100Km: result.gearsOnly.litresPer100Km,
      saving: savingPercent(today, result.gearsOnly.litresPer100Km),
      minutes: result.gearsOnly.minutes,
      savingEngineOff: null,
    },
    ...result.cases.map((item, index): CaseRow => ({
      key: `case-${index}`,
      label: describeCase(item),
      isMain: item === mainCase,
      litresPer100Km: item.litresPer100Km,
      saving: savingPercent(today, item.litresPer100Km),
      minutes: item.minutes,
      savingEngineOff:
        item.kind === "following" ? savingPercent(today, item.litresPer100KmEngineOffLongStops) : null,
    })),
  ];
  const isTraffic = route.kind === "traffic";
  const scale = Math.max(5, 5 * Math.ceil(Math.max(...rows.map((row) => row.saving)) / 5));
  const ticks = Array.from({ length: scale / 5 + 1 }, (_, index) => 5 * index);
  const width = (value: number): string => `${(100 * Math.max(value, 0)) / scale}%`;

  const planned = rows.slice(1).map((row) => row.saving);
  const title = isTraffic
    ? `Between ${percent(Math.min(...planned))} and ${percent(Math.max(...planned))}, depending on the gap and how far the car sees`
    : `From ${percent(Math.min(...planned))} to ${percent(Math.max(...planned))}, depending on how much later the car may arrive`;

  return (
    <Card
      title={title}
      subtitle={
        isTraffic
          ? "The plan follows the car in front. Each bar is the fuel saved against today under one rule: how many seconds it may fall behind, and how far ahead it knows what the traffic will do. The blue bar is the rule used everywhere else on this page."
          : "The plan never drives faster than today's driver, so it needs a little more time. Each bar is the fuel saved against today for one amount of extra time. The blue bar is the one used everywhere else on this page."
      }
    >
      <table className="cases">
        <thead>
          <tr>
            <th scope="col">Case</th>
            <th scope="col" className="cases-plot-cell">
              <div className="cases-track cases-axis" aria-hidden="true">
                {ticks.map((tick) => (
                  <span key={tick} style={{ left: width(tick) }}>
                    {tick} %
                  </span>
                ))}
              </div>
            </th>
            <th scope="col" className="cases-number">
              Saved
            </th>
            <th scope="col" className="cases-number">
              L/100 km
            </th>
            <th scope="col" className="cases-number">
              Travel time
            </th>
            {isTraffic && (
              <th scope="col" className="cases-number">
                Saved, engine off at stops
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className={row.isMain ? "cases-main" : undefined}>
              <th scope="row">
                {row.label}
                {row.isMain && <span className="cases-tag">shown above</span>}
              </th>
              <td className="cases-plot-cell" aria-hidden="true">
                <div className="cases-track">
                  {ticks.map((tick) => (
                    <span key={tick} className="cases-gridline" style={{ left: width(tick) }} />
                  ))}
                  <span
                    className={row.isMain ? "cases-bar cases-bar-main" : "cases-bar"}
                    style={{ width: width(row.saving) }}
                    title={`${row.label}: ${percent(row.saving)} saved`}
                  />
                </div>
              </td>
              <td className="cases-number cases-saved">{percent(row.saving)}</td>
              <td className="cases-number">{litresPer100Km(row.litresPer100Km)}</td>
              <td className="cases-number">{duration(row.minutes)}</td>
              {isTraffic && (
                <td className="cases-number">{row.savingEngineOff === null ? "–" : percent(row.savingEngineOff)}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {isTraffic && (
        <p className="cases-footnote">
          “Engine off at stops” is a supplementary estimate: the engine is switched off at stops longer than 10 s and
          each restart is charged the fuel of 10 s of idling. It rests on a single published measurement.
        </p>
      )}
    </Card>
  );
}
