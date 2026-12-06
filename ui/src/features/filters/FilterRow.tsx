import type { Route, Vehicle } from "../../data/resultsSchema";
import "./FilterRow.css";

interface FilterRowProps {
  vehicles: Vehicle[];
  routes: Route[];
  vehicleId: string;
  routeId: string;
  onVehicleChange: (vehicleId: string) => void;
  onRouteChange: (routeId: string) => void;
}

/** The one place where the vehicle and the road are chosen; everything below follows it. */
export function FilterRow({ vehicles, routes, vehicleId, routeId, onVehicleChange, onRouteChange }: FilterRowProps) {
  return (
    <div className="filters">
      <label className="filter">
        <span className="filter-label">Vehicle</span>
        <select value={vehicleId} onChange={(event) => onVehicleChange(event.target.value)}>
          {vehicles.map((vehicle) => (
            <option key={vehicle.id} value={vehicle.id}>
              {vehicle.name}
            </option>
          ))}
        </select>
      </label>
      <div className="filter">
        <span className="filter-label" id="road-filter">
          Road
        </span>
        <div className="segments" role="group" aria-labelledby="road-filter">
          {routes.map((route) => (
            <button
              key={route.id}
              type="button"
              className={route.id === routeId ? "segment segment-selected" : "segment"}
              aria-pressed={route.id === routeId}
              onClick={() => onRouteChange(route.id)}
            >
              {route.name}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
