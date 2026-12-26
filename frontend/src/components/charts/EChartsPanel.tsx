import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { EChartsOption } from "echarts";
import { useTheme } from "@/lib/theme";

interface EChartsPanelProps {
  option: EChartsOption;
  height?: number;
  className?: string;
}

export function EChartsPanel({ option, height = 280, className }: EChartsPanelProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { theme } = useTheme();

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: "svg" });
    chartRef.current = chart;

    const ro = new ResizeObserver(() => {
      chart.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const isDark = theme === "dark";
    const textColor = isDark ? "#CBD5E1" : "#334155";
    const mutedLine = isDark ? "rgba(148,163,184,0.18)" : "rgba(15,39,70,0.08)";
    const tooltipBg = isDark ? "#0F2746" : "#FFFFFF";
    const tooltipBorder = isDark ? "#26466E" : "#CBD5E1";

    // Automatically uplift dark-navy series colors in dark mode for crisp contrast
    const adaptDarkColor = (value: unknown): unknown => {
      if (!isDark) return value;
      if (typeof value === "string") {
        const norm = value.trim().toLowerCase();
        if (norm === "#0b1f3a") return "#60A5FA";
        if (norm === "rgba(11, 31, 58, 0.08)") return "rgba(96, 165, 250, 0.14)";
        return value;
      }
      if (Array.isArray(value)) return value.map(adaptDarkColor);
      if (value && typeof value === "object") {
        const next: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
          next[k] = adaptDarkColor(v);
        }
        return next;
      }
      return value;
    };

    const adaptedOption = adaptDarkColor(option) as EChartsOption;

    const merged: EChartsOption = {
      backgroundColor: "transparent",
      textStyle: {
        fontFamily: "Inter, system-ui, sans-serif",
        color: textColor,
      },
      tooltip: {
        trigger: "axis",
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        borderWidth: 1,
        textStyle: { color: isDark ? "#F1F5F9" : "#0B1F3A", fontSize: 12 },
        ...(typeof adaptedOption.tooltip === "object" ? adaptedOption.tooltip : {}),
      },
      grid: {
        left: 48,
        right: 28,
        top: 34,
        bottom: 40,
        containLabel: false,
        ...(typeof adaptedOption.grid === "object" ? adaptedOption.grid : {}),
      },
      ...adaptedOption,
    };

    if (merged.legend && !Array.isArray(merged.legend)) {
      merged.legend = {
        ...merged.legend,
        textStyle: {
          color: textColor,
          fontSize: 11,
          ...(typeof merged.legend.textStyle === "object" ? merged.legend.textStyle : {}),
        },
      };
    }

    if (merged.xAxis && !Array.isArray(merged.xAxis)) {
      merged.xAxis = {
        axisLine: { lineStyle: { color: mutedLine } },
        axisLabel: { color: textColor, fontSize: 11 },
        nameTextStyle: { color: textColor, fontSize: 10 },
        splitLine: { show: false },
        ...merged.xAxis,
      };
    }
    if (merged.yAxis && !Array.isArray(merged.yAxis)) {
      merged.yAxis = {
        axisLabel: { color: textColor, fontSize: 11 },
        nameTextStyle: { color: textColor, fontSize: 10 },
        splitLine: { lineStyle: { color: mutedLine, type: "dashed" } },
        ...merged.yAxis,
      };
    }

    chart.setOption(merged, { notMerge: true });
  }, [option, theme]);

  return <div ref={containerRef} style={{ height }} className={className ?? "w-full"} />;
}
