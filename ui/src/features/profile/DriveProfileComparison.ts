import type { DriveSeries, Route, SeriesPair } from "../../data/resultsSchema";

/** One drive read off at the shared distances. */
export interface DriveAlongRoad {
  speedKmh: number[];
  gear: number[];
  litres: number[];
}

/** Fuel saved on one stretch of road by the optimized drive (negative: it uses more there). */
export interface RoadStretchSaving {
  fromKm: number;
  toKm: number;
  savedLitresPer100Km: number;
}

/** A stretch of road with the fuel each drive burns on it. */
export interface RoadStretch {
  fromKm: number;
  toKm: number;
  todayLitres: number;
  optimizedLitres: number;
}

const GRID_POINTS = 4000;

/**
 * Today's drive and the optimized drive placed on one set of distances along the road.
 *
 * The two drives are recorded once a second and so at different places; charts that compare them
 * need both at the same places. Speed and fuel are read between samples, the gear is taken from the
 * sample before, and at a standstill (several samples at one place) the last sample counts, so the
 * fuel burned while standing is included.
 */
export class DriveProfileComparison {
  readonly km: number[];
  readonly today: DriveAlongRoad;
  readonly optimized: DriveAlongRoad;
  readonly elevationM: number[];

  constructor(series: SeriesPair, route: Route) {
    const lengthKm = Math.min(lastOf(series.today.km), lastOf(series.planned.km));
    this.km = Array.from({ length: GRID_POINTS + 1 }, (_, index) => (lengthKm * index) / GRID_POINTS);
    this.today = DriveProfileComparison.alongRoad(series.today, this.km);
    this.optimized = DriveProfileComparison.alongRoad(series.planned, this.km);
    this.elevationM = this.km.map((place) => {
      const before = indexAtOrBefore(route.elevation.km, place);
      return between(route.elevation.km, route.elevation.metres, before, place);
    });
  }

  /** Fuel saved per stretch when the road is cut into `count` equal stretches. */
  savingByStretch(count: number): RoadStretchSaving[] {
    const stretches: RoadStretchSaving[] = [];
    const perStretch = Math.floor(GRID_POINTS / count);
    for (let first = 0; first + perStretch <= GRID_POINTS; first += perStretch) {
      const last = first + perStretch;
      const fromKm = valueAt(this.km, first);
      const toKm = valueAt(this.km, last);
      const todayLitres = valueAt(this.today.litres, last) - valueAt(this.today.litres, first);
      const optimizedLitres = valueAt(this.optimized.litres, last) - valueAt(this.optimized.litres, first);
      stretches.push({ fromKm, toKm, savedLitresPer100Km: (100 * (todayLitres - optimizedLitres)) / (toKm - fromKm) });
    }
    return stretches;
  }

  /** Litres the optimized drive has saved from the start up to each place. */
  savedLitres(): number[] {
    return this.today.litres.map((litres, index) => litres - valueAt(this.optimized.litres, index));
  }

  /** The stretch of the given length on which the optimized drive saves the most fuel. */
  mostSavingStretch(lengthKm: number): RoadStretch {
    const roadKm = lastOf(this.km);
    const points = Math.max(1, Math.min(GRID_POINTS, Math.round((lengthKm / roadKm) * GRID_POINTS)));
    const saved = this.savedLitres();
    let bestFirst = 0;
    let bestSaving = -Infinity;
    for (let first = 0; first + points <= GRID_POINTS; first += 1) {
      const saving = valueAt(saved, first + points) - valueAt(saved, first);
      if (saving > bestSaving) {
        bestSaving = saving;
        bestFirst = first;
      }
    }
    const last = bestFirst + points;
    return {
      fromKm: valueAt(this.km, bestFirst),
      toKm: valueAt(this.km, last),
      todayLitres: valueAt(this.today.litres, last) - valueAt(this.today.litres, bestFirst),
      optimizedLitres: valueAt(this.optimized.litres, last) - valueAt(this.optimized.litres, bestFirst),
    };
  }

  private static alongRoad(drive: DriveSeries, places: number[]): DriveAlongRoad {
    const speedKmh: number[] = [];
    const gear: number[] = [];
    const litres: number[] = [];
    let sample = 0;
    for (const place of places) {
      while (sample + 1 < drive.km.length && valueAt(drive.km, sample + 1) <= place) {
        sample += 1;
      }
      speedKmh.push(between(drive.km, drive.speedKmh, sample, place));
      litres.push(between(drive.km, drive.litres, sample, place));
      gear.push(valueAt(drive.gear, sample));
    }
    return { speedKmh, gear, litres };
  }
}

function valueAt(values: number[], index: number): number {
  const value = values[index];
  if (value === undefined) {
    throw new RangeError(`No value at position ${index} of ${values.length}`);
  }
  return value;
}

function lastOf(values: number[]): number {
  return valueAt(values, values.length - 1);
}

function indexAtOrBefore(places: number[], place: number): number {
  let low = 0;
  let high = places.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (valueAt(places, middle) <= place) {
      low = middle;
    } else {
      high = middle - 1;
    }
  }
  return low;
}

/** Value at `place`, on the straight line from sample `before` to the next one. */
function between(places: number[], values: number[], before: number, place: number): number {
  const start = valueAt(places, before);
  const value = valueAt(values, before);
  if (before + 1 >= places.length || place <= start) {
    return value;
  }
  const end = valueAt(places, before + 1);
  if (end <= start) {
    return value;
  }
  const share = Math.min((place - start) / (end - start), 1);
  return value + share * (valueAt(values, before + 1) - value);
}
