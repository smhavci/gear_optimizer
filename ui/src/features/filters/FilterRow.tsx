import type { Catalog } from "../../data/resultsSchema";
import { percent, savingPercent, wholeNumber } from "../../shared/format";
import { mainCaseOf, resultFor } from "../results/plannedCases";
import "./FilterRow.css";

interface FilterRowProps {
  catalog: Catalog;
  vehicleId: string;
  routeId: string;
  onVehicleChange: (vehicleId: string) => void;
  onRouteChange: (routeId: string) => void;
}

interface Choice {
  id: string;
  title: string;
  detail: string;
  /** Fuel saved with this choice and the other current choice, if that result exists. */
  saving: number | null;
}

function savingOf(catalog: Catalog, vehicleId: string, routeId: string): number | null {
  const result = resultFor(catalog, vehicleId, routeId);
  if (result === undefined) {
    return null;
  }
  return savingPercent(result.today.litresPer100Km, mainCaseOf(result, catalog).litresPer100Km);
}

/** "2018 Mazda6 2.5L" reads better as the model with the year beneath it. */
function splitYear(name: string): { year: string | null; model: string } {
  const match = /^(\d{4})\s+(.+)$/.exec(name);
  return match?.[1] !== undefined && match[2] !== undefined ? { year: match[1], model: match[2] } : { year: null, model: name };
}

/** "Kas - Kemer (coast road)" carries the kind of road in brackets. */
function splitKind(name: string): { place: string; kind: string | null } {
  const match = /^(.+?)\s*\((.+)\)$/.exec(name);
  return match?.[1] !== undefined && match[2] !== undefined ? { place: match[1], kind: match[2] } : { place: name, kind: null };
}

function ChoiceGroup(props: {
  label: string;
  hint: string;
  className: string;
  choices: Choice[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <fieldset className="choice-group">
      <legend>
        <span className="choice-group-label">{props.label}</span>
        <span className="choice-group-hint">{props.hint}</span>
      </legend>
      <div className={`choices ${props.className}`}>
        {props.choices.map((choice) => (
          <button
            key={choice.id}
            type="button"
            className={choice.id === props.selectedId ? "choice choice-selected" : "choice"}
            aria-pressed={choice.id === props.selectedId}
            onClick={() => props.onSelect(choice.id)}
          >
            <span className="choice-title">{choice.title}</span>
            <span className="choice-detail">{choice.detail}</span>
            {choice.saving !== null && <span className="choice-saving">−{percent(choice.saving)}</span>}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

/**
 * Where the car and the road are chosen. Every option already shows the fuel it saves together with
 * the other current choice, so the options can be compared before one is picked.
 */
export function FilterRow({ catalog, vehicleId, routeId, onVehicleChange, onRouteChange }: FilterRowProps) {
  const vehicles = catalog.vehicles.map((vehicle): Choice => {
    const { year, model } = splitYear(vehicle.name);
    return {
      id: vehicle.id,
      title: model,
      detail: `${year === null ? "" : `${year} · `}${vehicle.gearCount}-speed`,
      saving: savingOf(catalog, vehicle.id, routeId),
    };
  });
  const routes = catalog.routes.map((route): Choice => {
    const { place, kind } = splitKind(route.name);
    return {
      id: route.id,
      title: place,
      detail: `${kind === null ? "" : `${kind} · `}${wholeNumber(route.distanceKm)} km · ${wholeNumber(route.meanSpeedKmh)} km/h`,
      saving: savingOf(catalog, vehicleId, route.id),
    };
  });
  return (
    <div className="picker">
      <ChoiceGroup
        label="Road"
        hint="with its length, today's average speed, and the fuel the chosen car saves on it"
        className="choices-roads"
        choices={routes}
        selectedId={routeId}
        onSelect={onRouteChange}
      />
      <ChoiceGroup
        label="Car"
        hint="with the fuel it saves on the chosen road"
        className="choices-cars"
        choices={vehicles}
        selectedId={vehicleId}
        onSelect={onVehicleChange}
      />
    </div>
  );
}
