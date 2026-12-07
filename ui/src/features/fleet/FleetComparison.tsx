import type { Catalog, Route } from "../../data/resultsSchema";
import { Card, Legend } from "../../shared/Card";
import { litresPer100Km, percent, savingPercent } from "../../shared/format";
import { useThemeColors } from "../../theme/useThemeColors";
import { mainCaseOf, resultFor } from "../results/plannedCases";
import "./FleetComparison.css";

interface FleetComparisonProps {
  catalog: Catalog;
  route: Route;
  selectedVehicleId: string;
  onSelectVehicle: (vehicleId: string) => void;
}

interface FleetRow {
  vehicleId: string;
  name: string;
  ownShiftSchedule: boolean;
  today: number;
  optimized: number;
}

function ticksBetween(low: number, high: number): number[] {
  const ticks: number[] = [];
  for (let tick = Math.ceil(low); tick <= Math.floor(high); tick += 1) {
    ticks.push(tick);
  }
  return ticks;
}

/** Every vehicle on the chosen road: where its consumption is today and where the optimized drive puts it. */
export function FleetComparison({ catalog, route, selectedVehicleId, onSelectVehicle }: FleetComparisonProps) {
  const colors = useThemeColors();
  const rows = catalog.vehicles.flatMap((vehicle): FleetRow[] => {
    const result = resultFor(catalog, vehicle.id, route.id);
    if (result === undefined) {
      return [];
    }
    return [
      {
        vehicleId: vehicle.id,
        name: vehicle.name,
        ownShiftSchedule: vehicle.ownShiftSchedule,
        today: result.today.litresPer100Km,
        optimized: mainCaseOf(result, catalog).litresPer100Km,
      },
    ];
  });
  const low = Math.floor(Math.min(...rows.map((row) => row.optimized)) - 0.3);
  const high = Math.ceil(Math.max(...rows.map((row) => row.today)) + 0.3);
  const place = (value: number): string => `${(100 * (value - low)) / (high - low)}%`;
  const ticks = ticksBetween(low, high);
  const anyBorrowedSchedule = rows.some((row) => !row.ownShiftSchedule);
  const savings = rows.map((row) => savingPercent(row.today, row.optimized));
  const least = Math.min(...savings);
  const most = Math.max(...savings);
  const title =
    least > 0
      ? `Every car saves on this road, between ${percent(least)} and ${percent(most)}`
      : `On this road the change in fuel ranges from ${percent(least)} to ${percent(most)}`;

  return (
    <Card
      title={title}
      subtitle="Each line is one car: the grey dot is its consumption today, the blue dot with the plan, in litres per 100 km. Further left means less fuel. Select a car to see it above."
      aside={
        <Legend
          entries={[
            { label: "Today", color: colors.today, mark: "box" },
            { label: "Optimized", color: colors.optimized, mark: "box" },
          ]}
        />
      }
    >
      <table className="fleet">
        <thead>
          <tr>
            <th scope="col">Car</th>
            <th scope="col" className="fleet-plot-cell">
              <div className="fleet-track fleet-axis" aria-hidden="true">
                {ticks.map((tick) => (
                  <span key={tick} style={{ left: place(tick) }}>
                    {tick}
                  </span>
                ))}
              </div>
            </th>
            <th scope="col" className="fleet-number">
              Today
            </th>
            <th scope="col" className="fleet-number">
              Optimized
            </th>
            <th scope="col" className="fleet-number">
              Saved
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.vehicleId} className={row.vehicleId === selectedVehicleId ? "fleet-selected" : undefined}>
              <th scope="row">
                <button
                  type="button"
                  className="fleet-name"
                  aria-pressed={row.vehicleId === selectedVehicleId}
                  onClick={() => onSelectVehicle(row.vehicleId)}
                >
                  {row.name}
                  {!row.ownShiftSchedule && <span aria-hidden="true"> *</span>}
                </button>
              </th>
              <td className="fleet-plot-cell" aria-hidden="true">
                <div className="fleet-track">
                  {ticks.map((tick) => (
                    <span key={tick} className="fleet-gridline" style={{ left: place(tick) }} />
                  ))}
                  <span
                    className="fleet-link"
                    style={{ left: place(row.optimized), right: `calc(100% - ${place(row.today)})` }}
                  />
                  <span className="fleet-dot fleet-dot-today" style={{ left: place(row.today) }} />
                  <span className="fleet-dot fleet-dot-optimized" style={{ left: place(row.optimized) }} />
                </div>
              </td>
              <td className="fleet-number">{litresPer100Km(row.today)}</td>
              <td className="fleet-number">{litresPer100Km(row.optimized)}</td>
              <td className="fleet-number fleet-saved">{percent(savingPercent(row.today, row.optimized))}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {anyBorrowedSchedule && (
        <p className="fleet-footnote">
          * No shift recording was available for this vehicle; its “today” gear behaviour is borrowed from a similar
          vehicle.
        </p>
      )}
    </Card>
  );
}
