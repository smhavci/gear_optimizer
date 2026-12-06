import { useEffect, useState } from "react";

/** The colour roles of tokens.css as values a canvas chart can use. */
export interface ThemeColors {
  surface: string;
  textPrimary: string;
  textSecondary: string;
  grid: string;
  axis: string;
  optimized: string;
  today: string;
  savesMuch: string;
  saves: string;
  neutral: string;
  costs: string;
  costsMuch: string;
}

const ROLE_VARIABLES: Record<keyof ThemeColors, string> = {
  surface: "--surface",
  textPrimary: "--text-primary",
  textSecondary: "--text-secondary",
  grid: "--grid",
  axis: "--axis",
  optimized: "--optimized",
  today: "--today",
  savesMuch: "--saves-much",
  saves: "--saves",
  neutral: "--neutral",
  costs: "--costs",
  costsMuch: "--costs-much",
};

function readColors(): ThemeColors {
  const style = getComputedStyle(document.documentElement);
  const read = (variable: string): string => style.getPropertyValue(variable).trim();
  return {
    surface: read(ROLE_VARIABLES.surface),
    textPrimary: read(ROLE_VARIABLES.textPrimary),
    textSecondary: read(ROLE_VARIABLES.textSecondary),
    grid: read(ROLE_VARIABLES.grid),
    axis: read(ROLE_VARIABLES.axis),
    optimized: read(ROLE_VARIABLES.optimized),
    today: read(ROLE_VARIABLES.today),
    savesMuch: read(ROLE_VARIABLES.savesMuch),
    saves: read(ROLE_VARIABLES.saves),
    neutral: read(ROLE_VARIABLES.neutral),
    costs: read(ROLE_VARIABLES.costs),
    costsMuch: read(ROLE_VARIABLES.costsMuch),
  };
}

/** Current colours; re-read when the system switches between light and dark. */
export function useThemeColors(): ThemeColors {
  const [colors, setColors] = useState<ThemeColors>(readColors);
  useEffect(() => {
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const update = (): void => setColors(readColors());
    scheme.addEventListener("change", update);
    return () => scheme.removeEventListener("change", update);
  }, []);
  return colors;
}
