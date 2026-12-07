import { useMemo, useState } from "react";
import type { Route } from "../../data/resultsSchema";
import { Card, Legend } from "../../shared/Card";
import { useEChart } from "../../shared/chart/useEChart";
import { kilometres, litres, percent, savingPercent } from "../../shared/format";
import { useThemeColors, type ThemeColors } from "../../theme/useThemeColors";
import type { DriveAlongRoad, DriveProfileComparison } from "./DriveProfileComparison";
import { profileChartOption, type ProfileChartSettings, type ProfileLine } from "./profileChartOption";
import "./DriveProfileCharts.css";

const CHART_GROUP = "drive-profile";
/** Length of the close-up: long enough to show a hill or a queue, short enough to see single manoeuvres. */
const CLOSE_UP_KM: Record<Route["kind"], number> = { open: 12, traffic: 3 };

interface DriveProfileChartsProps {
  comparison: DriveProfileComparison;
  gearCount: number;
  route: Route;
}

type Quantity = "speedKmh" | "gear";

function bothDrives(comparison: DriveProfileComparison, quantity: Quantity, colors: ThemeColors): ProfileLine[] {
  const line = (name: string, drive: DriveAlongRoad, color: string, emphasized: boolean): ProfileLine => ({
    name,
    color,
    values: drive[quantity],
    emphasized,
  });
  return [
    line("Today", comparison.today, colors.today, false),
    line("Optimized", comparison.optimized, colors.optimized, true),
  ];
}

function ProfileChart(props: { title: string; reading: string; height: number; settings: ProfileChartSettings }) {
  const option = useMemo(() => profileChartOption(props.settings), [props.settings]);
  const element = useEChart(option, CHART_GROUP);
  return (
    <div className="profile-chart">
      <div className="profile-chart-heading">
        <h3 className="profile-chart-title">{props.title}</h3>
        <p className="profile-chart-reading">{props.reading}</p>
      </div>
      <div ref={element} style={{ height: props.height }} role="img" aria-label={props.title} />
    </div>
  );
}

/**
 * What the planned drive does differently, shown on the stretch of road where it saves the most.
 * Speed, road height, gear and fuel saved share one distance axis; each has its own chart because
 * their scales have nothing in common.
 */
export function DriveProfileCharts({ comparison, gearCount, route }: DriveProfileChartsProps) {
  const colors = useThemeColors();
  const [wholeRoad, setWholeRoad] = useState(false);
  const closeUp = useMemo(() => comparison.mostSavingStretch(CLOSE_UP_KM[route.kind]), [comparison, route.kind]);
  const charts = useMemo(() => {
    const shownKm: [number, number] | undefined = wholeRoad ? undefined : [closeUp.fromKm, closeUp.toKm];
    const shared = { colors, km: comparison.km, showDistanceControls: false, shownKm };
    const speed: ProfileChartSettings = {
      ...shared,
      lines: bothDrives(comparison, "speedKmh", colors),
      unit: "km/h",
      decimals: 0,
      yMin: 0,
    };
    const height: ProfileChartSettings = {
      ...shared,
      lines: [{ name: "Road height", color: colors.neutral, values: comparison.elevationM, emphasized: false }],
      unit: "m",
      decimals: 0,
      wash: true,
    };
    const gear: ProfileChartSettings = {
      ...shared,
      lines: bothDrives(comparison, "gear", colors),
      unit: "",
      decimals: 0,
      stepped: true,
      yMin: 1,
      yMax: gearCount,
      yInterval: 1,
    };
    const saved: ProfileChartSettings = {
      ...shared,
      lines: [{ name: "Saved so far", color: colors.optimized, values: comparison.savedLitres(), emphasized: true }],
      unit: "L",
      decimals: 2,
      wash: true,
      showDistanceControls: true,
    };
    return { speed, height, gear, saved };
  }, [comparison, gearCount, colors, wholeRoad, closeUp]);

  const closeUpSaving = savingPercent(closeUp.todayLitres, closeUp.optimizedLitres);
  return (
    <Card
      title="What the planned drive does differently"
      subtitle={
        `The close-up shows the ${kilometres(closeUp.toKm - closeUp.fromKm)} km where the plan saves the most: ` +
        `kilometre ${kilometres(closeUp.fromKm)} to ${kilometres(closeUp.toKm)}. There the car burns ` +
        `${litres(closeUp.optimizedLitres)} L instead of ${litres(closeUp.todayLitres)} L, ${percent(closeUpSaving)} less. ` +
        "It is the best stretch, not a typical one; switch to the whole road to see the rest."
      }
      aside={
        <div className="profile-controls">
          <div className="profile-switch" role="group" aria-label="Part of the road shown">
            <button type="button" aria-pressed={!wholeRoad} onClick={() => setWholeRoad(false)}>
              Best stretch
            </button>
            <button type="button" aria-pressed={wholeRoad} onClick={() => setWholeRoad(true)}>
              Whole road
            </button>
          </div>
          <Legend
            entries={[
              { label: "Today", color: colors.today, mark: "line" },
              { label: "Optimized", color: colors.optimized, mark: "line" },
            ]}
          />
        </div>
      }
    >
      <ProfileChart
        title="Speed (km/h)"
        reading="Grey is today's driver, blue the planned drive. Where blue runs below grey, the plan is driving slower at that place."
        height={210}
        settings={charts.speed}
      />
      <ProfileChart
        title="Road height (m)"
        reading="The climbs and descents of the same stretch, to set against the speed above."
        height={130}
        settings={charts.height}
      />
      <ProfileChart
        title="Gear"
        reading="The gear each drive is in. A higher gear at the same speed means lower engine revs."
        height={150}
        settings={charts.gear}
      />
      <ProfileChart
        title="Fuel saved since the start (L)"
        reading="A rising line means the plan is saving fuel here; a flat line means both drives burn the same."
        height={200}
        settings={charts.saved}
      />
      <p className="profile-hint">
        Point at any chart to read all four at that place. Drag the bar under the last chart to move along the road.
      </p>
    </Card>
  );
}
