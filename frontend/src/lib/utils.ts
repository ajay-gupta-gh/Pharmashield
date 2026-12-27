import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Unavailable";
  }
  return value.toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Unavailable";
  }
  return `${value.toFixed(digits)}%`;
}

export function severityVariant(severity: string | null | undefined): "critical" | "high" | "medium" | "low" | "neutral" {
  const s = (severity || "").toLowerCase();
  if (s.includes("crit") || s.includes("degrad") || s.includes("fail") || s.includes("error")) return "critical";
  if (s.includes("high") || s.includes("trigger") || s.includes("unqualif")) return "high";
  if (s.includes("med") || s.includes("watch") || s.includes("cond") || s.includes("pending") || s.includes("unverif") || s.includes("review")) return "medium";
  if (s.includes("low") || s.includes("health") || s.includes("qualif") || s.includes("verif") || s.includes("complete") || s.includes("success")) return "low";
  return "neutral";
}
