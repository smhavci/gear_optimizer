import type { Catalog, PlannedCase, VehicleRouteResult } from "../../data/resultsSchema";

/** The case whose drive is drawn in the charts: the one the study reports as its main result. */
export function mainCaseOf(result: VehicleRouteResult, catalog: Catalog): PlannedCase {
  const wanted = catalog.mainCase;
  const found = result.cases.find((item) =>
    item.kind === "ceiling"
      ? item.delayShare === wanted.delayShare
      : item.lagSeconds === wanted.lagSeconds && item.previewSeconds === wanted.previewSeconds,
  );
  const first = result.cases[0];
  if (found !== undefined) {
    return found;
  }
  if (first === undefined) {
    throw new RangeError(`No planned case for ${result.vehicleId} on ${result.routeId}`);
  }
  return first;
}

/** What the car was allowed to do in a case, in a few words. */
export function describeCase(item: PlannedCase): string {
  if (item.kind === "ceiling") {
    return `Arrives ${(100 * item.delayShare).toFixed(0)} % later`;
  }
  const sees = item.previewSeconds === null ? "knows the whole trip" : `sees ${item.previewSeconds.toFixed(0)} s ahead`;
  return `Up to ${item.lagSeconds.toFixed(0)} s behind, ${sees}`;
}

/** The rule the optimized drive obeys in a case, as a full sentence for the page header. */
export function explainCase(item: PlannedCase): string {
  if (item.kind === "ceiling") {
    return (
      "The optimized drive never exceeds the speed limit or the comfortable bend speed, and may arrive " +
      `${(100 * item.delayShare).toFixed(0)} % later.`
    );
  }
  const sees =
    item.previewSeconds === null
      ? "It knows the whole trip of the car ahead in advance."
      : `It only knows what the car ahead does in the next ${item.previewSeconds.toFixed(0)} seconds.`;
  return `The optimized drive never passes the car ahead and stays at most ${item.lagSeconds.toFixed(0)} seconds behind it. ${sees}`;
}

export function resultFor(catalog: Catalog, vehicleId: string, routeId: string): VehicleRouteResult | undefined {
  return catalog.results.find((item) => item.vehicleId === vehicleId && item.routeId === routeId);
}
