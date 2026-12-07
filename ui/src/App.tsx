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

  const picker = (
    <FilterRow
      catalog={catalog}
      vehicleId={vehicleId}
      routeId={routeId}
      onVehicleChange={setVehicleId}
      onRouteChange={setRouteId}
    />
  );
  if (vehicle === undefined || route === undefined || result === undefined) {
    return (
      <>
        {picker}
        <Message problem text="There is no result for this car on this road. Choose another one, or re-create the result files." />
      </>
    );
  }
  const mainCase = mainCaseOf(result, catalog);
  return (
    <>
      {picker}
      <div className="overview">
        <SummaryTiles result={result} mainCase={mainCase} route={route} vehicleName={vehicle.name} />
        <RouteMap route={route} comparison={comparison} todayLitresPer100Km={result.today.litresPer100Km} />
      </div>
      <p className="rule-of-the-plan">
        <strong>The rule on this road.</strong> {explainCase(mainCase)}
      </p>
      {series.status === "failed" && <Message problem text={series.readerMessage} />}
      {series.status === "loading" && <Message text="Reading the drive along the road…" />}
      {comparison !== null && (
        <DriveProfileCharts
          // A new car or road starts again on its own best stretch.
          key={`${vehicleId}/${routeId}`}
          comparison={comparison}
          gearCount={vehicle.gearCount}
          route={route}
        />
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
        <h1>How much fuel can a car save by planning its gears and speed?</h1>
        <p className="page-lead">
          Ten automatic cars were driven, in a computer model, over four real roads in Türkiye. Each trip was driven
          twice and the fuel compared.
        </p>
        <dl className="page-terms">
          <div>
            <dt>
              <span className="term-key term-key-today" />
              Today
            </dt>
            <dd>The car is driven the usual way and its gearbox shifts like the factory one.</dd>
          </div>
          <div>
            <dt>
              <span className="term-key term-key-optimized" />
              Optimized
            </dt>
            <dd>
              Speed and gear are planned ahead for every second of the trip, so that the least fuel is burned without
              breaking the rules of the road.
            </dd>
          </div>
        </dl>
      </header>
      {catalog.status === "loading" && <Message text="Reading the results…" />}
      {catalog.status === "failed" && <Message problem text={catalog.readerMessage} />}
      {catalog.status === "ready" && <Dashboard catalog={catalog.value} />}
    </main>
  );
}
