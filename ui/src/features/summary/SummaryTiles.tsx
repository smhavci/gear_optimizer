import type { PlannedCase, Route, VehicleRouteResult } from "../../data/resultsSchema";
import {
  duration,
  litres,
  litresPer100Km,
  minutesDifference,
  percent,
  savingPercent,
  wholeNumber,
} from "../../shared/format";
import "./SummaryTiles.css";

interface SummaryTilesProps {
  result: VehicleRouteResult;
  mainCase: PlannedCase;
  route: Route;
}

interface TileProps {
  label: string;
  value: string;
  unit?: string;
  note: string;
}

function Tile({ label, value, unit, note }: TileProps) {
  return (
    <div className="tile">
      <p className="tile-label">{label}</p>
      <p className="tile-value">
        {value}
        {unit !== undefined && <span className="tile-unit"> {unit}</span>}
      </p>
      <p className="tile-note">{note}</p>
    </div>
  );
}

/** The headline numbers of the chosen vehicle and road: one saving, and what it is made of. */
export function SummaryTiles({ result, mainCase, route }: SummaryTilesProps) {
  const saving = savingPercent(result.today.litresPer100Km, mainCase.litresPer100Km);
  const gearsOnly = savingPercent(result.today.litresPer100Km, result.gearsOnly.litresPer100Km);
  const litresSaved = result.today.litres - mainCase.litres;
  const lastTile: TileProps =
    route.kind === "traffic"
      ? {
          label: "Full stops",
          value: `${wholeNumber(result.today.stops)} → ${wholeNumber(mainCase.stops)}`,
          note: "times the car comes to rest on the way",
        }
      : {
          label: "Gear changes",
          value: `${wholeNumber(result.today.gearChanges)} → ${wholeNumber(mainCase.gearChanges)}`,
          note: "today → optimized, over the whole road",
        };
  return (
    <div className="tiles">
      <div className="tile tile-hero">
        <p className="tile-label">Fuel saved</p>
        <p className="hero-value">{percent(saving)}</p>
        <p className="tile-note">
          {litres(litresSaved)} L less on this {wholeNumber(route.distanceKm)} km trip. Choosing gears alone gives{" "}
          {percent(gearsOnly)}.
        </p>
      </div>
      <Tile
        label="Today"
        value={litresPer100Km(result.today.litresPer100Km)}
        unit="L/100 km"
        note={`${litres(result.today.litres)} L for the trip`}
      />
      <Tile
        label="Optimized"
        value={litresPer100Km(mainCase.litresPer100Km)}
        unit="L/100 km"
        note={`${litres(mainCase.litres)} L for the trip`}
      />
      <Tile
        label="Travel time"
        value={duration(mainCase.minutes)}
        note={`${minutesDifference(mainCase.minutes - result.today.minutes)} against today's ${duration(result.today.minutes)}`}
      />
      <Tile {...lastTile} />
    </div>
  );
}
