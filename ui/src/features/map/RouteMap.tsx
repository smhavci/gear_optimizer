import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useRef } from "react";
import type { Route } from "../../data/resultsSchema";
import { Card, Legend } from "../../shared/Card";
import { kilometres, litresPer100Km } from "../../shared/format";
import { useThemeColors } from "../../theme/useThemeColors";
import type { DriveProfileComparison } from "../profile/DriveProfileComparison";
import { SavingClasses } from "./savingClasses";
import "./RouteMap.css";

const STRETCHES = 150;
/** OpenStreetMap's own tiles need no key; RouteMap.css fades them to a pale grey ground. */
const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

interface RouteMapProps {
  route: Route;
  /** Absent while the drive of a newly chosen vehicle or road is still being read. */
  comparison: DriveProfileComparison | null;
  todayLitresPer100Km: number;
}

function pointsBetween(route: Route, fromKm: number, toKm: number): L.LatLngTuple[] {
  const points: L.LatLngTuple[] = [];
  route.line.km.forEach((place, index) => {
    const latitude = route.line.latitude[index];
    const longitude = route.line.longitude[index];
    if (latitude === undefined || longitude === undefined) {
      return;
    }
    const next = route.line.km[index + 1] ?? place;
    const previous = route.line.km[index - 1] ?? place;
    // Keep one point beyond each end so neighbouring stretches join without a gap.
    if (next >= fromKm && previous <= toKm) {
      points.push([latitude, longitude]);
    }
  });
  return points;
}

/** The road on a map, coloured by where the optimized drive saves fuel. */
export function RouteMap({ route, comparison, todayLitresPer100Km }: RouteMapProps) {
  const colors = useThemeColors();
  const element = useRef<HTMLDivElement | null>(null);
  const map = useRef<L.Map | null>(null);
  const drawn = useRef<L.LayerGroup | null>(null);
  const classes = useMemo(() => new SavingClasses(colors, todayLitresPer100Km), [colors, todayLitresPer100Km]);

  useEffect(() => {
    if (element.current === null) {
      return undefined;
    }
    // Quarter zoom steps let the road fill the frame instead of stopping at the next whole step out.
    const created = L.map(element.current, { scrollWheelZoom: false, attributionControl: true, zoomSnap: 0.25 });
    created.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    L.tileLayer(TILE_URL, { attribution: TILE_CREDIT, maxZoom: 18 }).addTo(created);
    map.current = created;
    drawn.current = L.layerGroup().addTo(created);
    return () => {
      created.remove();
      map.current = null;
      drawn.current = null;
    };
  }, []);

  useEffect(() => {
    const whole = route.line.latitude.flatMap((latitude, index): L.LatLngTuple[] => {
      const longitude = route.line.longitude[index];
      return longitude === undefined ? [] : [[latitude, longitude]];
    });
    map.current?.fitBounds(L.latLngBounds(whole), { padding: [40, 40] });
  }, [route]);

  useEffect(() => {
    const layer = drawn.current;
    if (layer === null) {
      return;
    }
    layer.clearLayers();
    const wholeRoad = pointsBetween(route, 0, route.distanceKm);
    // A wider band in the page's ground colour under the road lifts it off the map behind.
    L.polyline(wholeRoad, { color: colors.surface, weight: 11, opacity: 0.85, interactive: false }).addTo(layer);
    if (comparison === null) {
      L.polyline(wholeRoad, { color: colors.neutral, weight: 6 }).addTo(layer);
    } else {
      for (const stretch of comparison.savingByStretch(STRETCHES)) {
        const saving = classes.of(stretch.savedLitresPer100Km);
        const sign = stretch.savedLitresPer100Km >= 0 ? "saves" : "uses";
        L.polyline(pointsBetween(route, stretch.fromKm, stretch.toKm), { color: saving.color, weight: 6, lineCap: "butt" })
          .bindTooltip(
            `km ${kilometres(stretch.fromKm)}–${kilometres(stretch.toKm)}: ${sign} ` +
              `${litresPer100Km(Math.abs(stretch.savedLitresPer100Km))} L/100 km`,
            { sticky: true },
          )
          .addTo(layer);
      }
    }
    const ends: [number, string][] = [
      [0, "Start"],
      [route.line.km.length - 1, "End"],
    ];
    for (const [index, label] of ends) {
      const latitude = route.line.latitude[index];
      const longitude = route.line.longitude[index];
      if (latitude !== undefined && longitude !== undefined) {
        L.circleMarker([latitude, longitude], {
          radius: 6,
          color: colors.surface,
          weight: 2,
          fillColor: colors.textPrimary,
          fillOpacity: 1,
        })
          .bindTooltip(label, { permanent: true, direction: "top", offset: [0, -6] })
          .addTo(layer);
      }
    }
  }, [route, comparison, classes, colors]);

  return (
    <Card
      title="Where on the road the fuel is saved"
      subtitle="Blue stretches are where the plan burns less than today's drive, grey where it makes no difference, red where it burns more."
      aside={<Legend entries={classes.classes.map((item) => ({ label: item.label, color: item.color, mark: "box" }))} />}
    >
      <div ref={element} className="route-map" role="img" aria-label={`Map of ${route.name}`} />
    </Card>
  );
}
