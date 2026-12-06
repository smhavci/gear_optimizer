import * as echarts from "echarts";
import type { EChartsOption } from "echarts";
import { useEffect, useRef, type RefObject } from "react";

/**
 * Draws an ECharts chart in the returned element and keeps it in step with `option` and the
 * element's size. Charts that share a `group` share their crosshair and zoom.
 */
export function useEChart(option: EChartsOption, group?: string): RefObject<HTMLDivElement | null> {
  const element = useRef<HTMLDivElement | null>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (element.current === null) {
      return undefined;
    }
    const created = echarts.init(element.current, undefined, { renderer: "canvas" });
    chart.current = created;
    if (group !== undefined) {
      created.group = group;
      echarts.connect(group);
    }
    const observer = new ResizeObserver(() => created.resize());
    observer.observe(element.current);
    return () => {
      observer.disconnect();
      created.dispose();
      chart.current = null;
    };
  }, [group]);

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true });
  }, [option, group]);

  return element;
}
