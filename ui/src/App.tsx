import { useMemo, useState } from "react";
import { ResultsRepository } from "./data/ResultsRepository";
import type { Catalog } from "./data/resultsSchema";
import { useLoaded } from "./data/useLoaded";
import { CaseComparison } from "./features/cases/CaseComparison";
import { FilterRow } from "./features/filters/FilterRow";
import { FleetComparison } from "./features/fleet/FleetComparison";
import { RouteMap } from "./features/map/RouteMap";
import { StudyNotes } from "./features/notes/StudyNotes";
import { DriveProfileCharts } from "./features/profile/DriveProfileCharts";
import { DriveProfileComparison } from "./features/profile/DriveProfileComparison";
import { explainCase, mainCaseOf, resultFor } from "./features/results/plannedCases";
import { SummaryTiles } from "./features/summary/SummaryTiles";
import { kilometres, wholeNumber } from "./shared/format";
import "./App.css";

const repository = new ResultsRepository(`${import.meta.env.BASE_URL}data`);

function Message({ text, problem }: { text: string; problem?: boolean }) {
  return (
    <p className={problem === true ? "message message-problem" : "message"} role={problem === true ? "alert" : "status"}>
      {text}
    </p>
  );
}

function Dashboard({ catalog }: { catalog: Catalog }) {
  // A link may name the vehicle and road to open with, e.g. ?vehicle=bmw_535d_2015&route=kas_kemer.
  const [vehicleId, setVehicleId] = useState(() => {
    const asked = new URLSearchParams(window.location.search).get("vehicle");
    return catalog.vehicles.find((item) => item.id === asked)?.id ?? catalog.vehicles[0]?.id ?? "";
  });
  const [routeId, setRouteId] = useState(() => {
    const asked = new URLSearchParams(window.location.search).get("route");
    return catalog.routes.find((item) => item.id === asked)?.id ?? catalog.routes[0]?.id ?? "";
  });
  const vehicle = catalog.vehicles.find((item) => item.id === vehicleId);
  const route = catalog.routes.find((item) => item.id === routeId);
  const result = resultFor(catalog, vehicleId, routeId);
  const series = useLoaded(`${vehicleId}/${routeId}`, (signal) => repository.loadSeries(vehicleId, routeId, signal));
  const loadedSeries = series.status === "ready" ? series.value : null;
  const comparison = useMemo(
    () => (loadedSeries !== null && route !== undefined ? new DriveProfileComparison(loadedSeries, route) : null),
    [loadedSeries, route],
  );

  const filters = (
    <FilterRow
      vehicles={catalog.vehicles}
      routes={catalog.routes}
      vehicleId={vehicleId}
      routeId={routeId}
      onVehicleChange={setVehicleId}
      onRouteChange={setRouteId}
    />
  );
  if (vehicle === undefined || route === undefined || result === undefined) {
    return (
      <>
        {filters}
        <Message problem text="There is no result for this vehicle on this road. Choose another one, or re-create the result files." />
      </>
    );
  }
  const mainCase = mainCaseOf(result, catalog);
  return (
    <>
      {filters}
      <p className="context">
        <strong>{route.name}</strong> · {kilometres(route.distanceKm)} km · {wholeNumber(route.totalClimbM)} m of climbing ·
        average {wholeNumber(route.meanSpeedKmh)} km/h today. {explainCase(mainCase)}
      </p>
      <div className="overview">
        <SummaryTiles result={result} mainCase={mainCase} route={route} vehicleName={vehicle.name} />
        <RouteMap route={route} comparison={comparison} todayLitresPer100Km={result.today.litresPer100Km} />
      </div>
      {series.status === "failed" && <Message problem text={series.readerMessage} />}
      {series.status === "loading" && <Message text="Reading the drive along the road…" />}
      {comparison !== null && (
        <DriveProfileCharts comparison={comparison} gearCount={vehicle.gearCount} vehicleName={vehicle.name} />
      )}
      <FleetComparison catalog={catalog} route={route} selectedVehicleId={vehicleId} onSelectVehicle={setVehicleId} />
      <CaseComparison result={result} mainCase={mainCase} route={route} />
      <StudyNotes route={route} />
    </>
  );
}

export function App() {
  const catalog = useLoaded("catalog", (signal) => repository.loadCatalog(signal));
  return (
    <main className="page">
      <header className="page-header">
        <div>
          <h1>Fuel-optimal gear and speed planning</h1>
          <p>
            Ten automatic cars on four roads in Türkiye. Fuel used today, against gears and speed planned second by
            second with dynamic programming.
          </p>
        </div>
      </header>
      {catalog.status === "loading" && <Message text="Reading the results…" />}
      {catalog.status === "failed" && <Message problem text={catalog.readerMessage} />}
      {catalog.status === "ready" && <Dashboard catalog={catalog.value} />}
    </main>
  );
}
