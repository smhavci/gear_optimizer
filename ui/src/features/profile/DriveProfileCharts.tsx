import { useMemo } from "react";
import { Card, Legend } from "../../shared/Card";
import { useEChart } from "../../shared/chart/useEChart";
import { useThemeColors, type ThemeColors } from "../../theme/useThemeColors";
import type { DriveAlongRoad, DriveProfileComparison } from "./DriveProfileComparison";
import { profileChartOption, type ProfileChartSettings, type ProfileLine } from "./profileChartOption";
import "./DriveProfileCharts.css";

const CHART_GROUP = "drive-profile";

interface DriveProfileChartsProps {
  comparison: DriveProfileComparison;
  gearCount: number;
  vehicleName: string;
}

type Quantity = "speedKmh" | "gear" | "litres";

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

function ProfileChart({ title, height, settings }: { title: string; height: number; settings: ProfileChartSettings }) {
  const option = useMemo(() => profileChartOption(settings), [settings]);
  const element = useEChart(option, CHART_GROUP);
  return (
    <div className="profile-chart">
      <h3 className="profile-chart-title">{title}</h3>
      <div ref={element} style={{ height }} role="img" aria-label={title} />
    </div>
  );
}

/**
 * Speed, gear, fuel and road height along the road, one above the other on a shared distance axis.
 * Each quantity has its own chart because their scales have nothing in common.
 */
export function DriveProfileCharts({ comparison, gearCount, vehicleName }: DriveProfileChartsProps) {
  const colors = useThemeColors();
  const charts = useMemo(() => {
    const shared = { colors, km: comparison.km, showDistanceControls: false };
    const speed: ProfileChartSettings = {
      ...shared,
      lines: bothDrives(comparison, "speedKmh", colors),
      unit: "km/h",
      decimals: 0,
      yMin: 0,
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
    const fuel: ProfileChartSettings = {
      ...shared,
      lines: bothDrives(comparison, "litres", colors),
      unit: "L",
      decimals: 2,
      endLabel: true,
      yMin: 0,
    };
    const height: ProfileChartSettings = {
      ...shared,
      lines: [{ name: "Road height", color: colors.neutral, values: comparison.elevationM, emphasized: false }],
      unit: "m",
      decimals: 0,
      wash: true,
      showDistanceControls: true,
    };
    return { speed, gear, fuel, height };
  }, [comparison, gearCount, colors]);

  return (
    <Card
      title={`Along the road, ${vehicleName}`}
      subtitle="Point at any chart to read all four at that place. Drag the ends of the bar at the bottom to zoom in on a stretch."
      aside={
        <Legend
          entries={[
            { label: "Today", color: colors.today, mark: "line" },
            { label: "Optimized", color: colors.optimized, mark: "line" },
          ]}
        />
      }
    >
      <ProfileChart title="Speed (km/h)" height={200} settings={charts.speed} />
      <ProfileChart title="Gear" height={150} settings={charts.gear} />
      <ProfileChart title="Fuel used since the start (L)" height={170} settings={charts.fuel} />
      <ProfileChart title="Road height above sea level (m)" height={190} settings={charts.height} />
    </Card>
  );
}
