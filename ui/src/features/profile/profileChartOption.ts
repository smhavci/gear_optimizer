import type { EChartsOption } from "echarts";
import type { ThemeColors } from "../../theme/useThemeColors";

export interface ProfileLine {
  name: string;
  color: string;
  values: number[];
  /** The drive the chart is about is drawn stronger than the one it is compared with. */
  emphasized: boolean;
}

export interface ProfileChartSettings {
  colors: ThemeColors;
  km: number[];
  lines: ProfileLine[];
  unit: string;
  decimals: number;
  /** Gears change in steps; speed, fuel and height change smoothly. */
  stepped?: boolean;
  /** A single line may carry a light wash down to the axis. */
  wash?: boolean;
  /** The value at the end of the road, written beside the line. */
  endLabel?: boolean;
  yMin?: number;
  yMax?: number;
  yInterval?: number;
  /** The stretch to open on; absent shows the whole road. */
  shownKm?: [number, number];
  /** Only the lowest chart of a stack shows the distance axis title and the zoom bar. */
  showDistanceControls: boolean;
}

/** Left and right margins are the same on every profile chart so their distance axes line up. */
const MARGIN_LEFT = 52;
const MARGIN_RIGHT = 64;
/** A canvas cannot read the page's font role, so the same family is named here. */
const CHART_FONT = '"IBM Plex Sans", system-ui, sans-serif';

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function profileChartOption(settings: ProfileChartSettings): EChartsOption {
  const { colors, km, lines, unit, decimals } = settings;
  const formatValue = (value: number): string => value.toFixed(decimals);
  return {
    animation: false,
    textStyle: { fontFamily: CHART_FONT },
    grid: {
      left: MARGIN_LEFT,
      right: MARGIN_RIGHT,
      top: 12,
      bottom: settings.showDistanceControls ? 78 : 22,
    },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: colors.axis, width: 1, type: "solid" } },
      backgroundColor: colors.surface,
      borderColor: colors.grid,
      textStyle: { color: colors.textPrimary, fontSize: 12 },
      formatter: (raw) => {
        const points = Array.isArray(raw) ? raw : [raw];
        const first = points[0];
        const place = first !== undefined && Array.isArray(first.value) ? Number(first.value[0]) : 0;
        const rows = points.map((point) => {
          const value = Array.isArray(point.value) ? Number(point.value[1]) : 0;
          const key = `<span style="display:inline-block;width:12px;height:2px;vertical-align:middle;margin-right:6px;background:${String(point.color)}"></span>`;
          return `<div>${key}<strong>${formatValue(value)} ${escapeHtml(unit)}</strong> <span style="color:${colors.textSecondary}">${escapeHtml(point.seriesName ?? "")}</span></div>`;
        });
        return `<div style="color:${colors.textSecondary};margin-bottom:2px">${place.toFixed(1)} km</div>${rows.join("")}`;
      },
    },
    xAxis: {
      type: "value",
      min: 0,
      max: km[km.length - 1],
      name: settings.showDistanceControls ? "Distance along the road (km)" : undefined,
      nameLocation: "middle",
      nameGap: 26,
      nameTextStyle: { color: colors.textSecondary, fontSize: 12 },
      axisLine: { lineStyle: { color: colors.axis } },
      axisTick: { show: false },
      // The road's exact length is not a round number; its label would crowd the last round one.
      // Likewise the start of a close-up; the whole road starts at a round 0.
      axisLabel: {
        color: colors.textSecondary,
        fontSize: 11,
        hideOverlap: true,
        showMaxLabel: false,
        showMinLabel: settings.shownKm === undefined,
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      min: settings.yMin,
      max: settings.yMax,
      interval: settings.yInterval,
      scale: settings.yMin === undefined,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: colors.textSecondary, fontSize: 11 },
      splitLine: { lineStyle: { color: colors.grid, width: 1, type: "solid" } },
    },
    dataZoom: [
      {
        type: "slider",
        show: settings.showDistanceControls,
        xAxisIndex: 0,
        // Points outside the shown stretch are dropped, so each chart's scale fits what is on screen.
        filterMode: "filter",
        startValue: settings.shownKm?.[0],
        endValue: settings.shownKm?.[1],
        height: 18,
        bottom: 8,
        borderColor: colors.grid,
        fillerColor: "rgba(37,125,224,0.12)",
        handleStyle: { color: colors.optimized, borderColor: colors.optimized },
        moveHandleSize: 0,
        showDataShadow: false,
        textStyle: { color: colors.textSecondary, fontSize: 11 },
        labelFormatter: (value: number) => `${value.toFixed(0)} km`,
        brushSelect: false,
      },
    ],
    series: lines.map((line) => ({
      type: "line",
      name: line.name,
      data: km.map((place, index) => [place, line.values[index] ?? 0]),
      showSymbol: false,
      step: settings.stepped === true ? "end" : undefined,
      sampling: settings.stepped === true ? undefined : "lttb",
      lineStyle: { color: line.color, width: line.emphasized ? 2 : 1.5, join: "round", cap: "round" },
      itemStyle: { color: line.color },
      areaStyle: settings.wash === true ? { color: line.color, opacity: 0.1 } : undefined,
      z: line.emphasized ? 3 : 2,
      // Two lines that end close together would print their end values on top of each other.
      labelLayout: settings.endLabel === true ? { moveOverlap: "shiftY" } : undefined,
      emphasis: { disabled: true },
      endLabel:
        settings.endLabel === true
          ? {
              show: true,
              color: colors.textPrimary,
              fontSize: 11,
              formatter: (point) => (Array.isArray(point.value) ? formatValue(Number(point.value[1])) : ""),
            }
          : undefined,
    })),
  };
}
