import type { PlannedCase, Route, VehicleRouteResult } from "../../data/resultsSchema";
import {
  duration,
  litres,
  litresPer100Km,
  minutesDifference,
  percent,
  savingPercent,
  signedDifference,
  wholeNumber,
} from "../../shared/format";
import "./SummaryTiles.css";

interface SummaryTilesProps {
  result: VehicleRouteResult;
  mainCase: PlannedCase;
  route: Route;
  vehicleName: string;
}

interface FigureRow {
  label: string;
  today: string;
  optimized: string;
  /** Optimized minus today, with its sign. */
  change: string;
  unit: string;
}

/** The headline of the chosen vehicle and road: one saving, then today against optimized, line by line. */
export function SummaryTiles({ result, mainCase, route, vehicleName }: SummaryTilesProps) {
  const saving = savingPercent(result.today.litresPer100Km, mainCase.litresPer100Km);
  const gearsOnly = savingPercent(result.today.litresPer100Km, result.gearsOnly.litresPer100Km);
  const rows: FigureRow[] = [
    {
      label: "Consumption",
      today: litresPer100Km(result.today.litresPer100Km),
      optimized: litresPer100Km(mainCase.litresPer100Km),
      change: signedDifference(mainCase.litresPer100Km - result.today.litresPer100Km, litresPer100Km),
      unit: "L/100 km",
    },
    {
      label: "Fuel for the trip",
      today: litres(result.today.litres),
      optimized: litres(mainCase.litres),
      change: signedDifference(mainCase.litres - result.today.litres, litres),
      unit: "L",
    },
    {
      label: "Travel time",
      today: duration(result.today.minutes),
      optimized: duration(mainCase.minutes),
      change: minutesDifference(mainCase.minutes - result.today.minutes),
      unit: "",
    },
    route.kind === "traffic"
      ? {
          label: "Full stops",
          today: wholeNumber(result.today.stops),
          optimized: wholeNumber(mainCase.stops),
          change: signedDifference(mainCase.stops - result.today.stops, wholeNumber),
          unit: "",
        }
      : {
          label: "Gear changes",
          today: wholeNumber(result.today.gearChanges),
          optimized: wholeNumber(mainCase.gearChanges),
          change: signedDifference(mainCase.gearChanges - result.today.gearChanges, wholeNumber),
          unit: "",
        },
  ];
  return (
    <section className="summary">
      <h2 className="summary-vehicle">{vehicleName}</h2>
      <p className="summary-label">Fuel saved by the planned drive on this road</p>
      <p className="summary-hero">
        {percent(saving).replace(" %", "")}
        <span className="summary-hero-unit">%</span>
      </p>
      <p className="summary-note">
        {litres(result.today.litres - mainCase.litres)} L less on this {wholeNumber(route.distanceKm)} km trip, arriving{" "}
        {minutesDifference(mainCase.minutes - result.today.minutes)} against today. Better gears alone, at today's
        speed, give {percent(gearsOnly)}.
      </p>
      <table className="summary-figures">
        <thead>
          <tr>
            <td />
            <th scope="col">Today</th>
            <th scope="col">Optimized</th>
            <th scope="col">Change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">
                {row.label}
                {row.unit !== "" && <span className="summary-unit"> {row.unit}</span>}
              </th>
              <td>{row.today}</td>
              <td className="summary-optimized">{row.optimized}</td>
              <td className="summary-change">{row.change}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
