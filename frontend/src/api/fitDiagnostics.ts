import { api } from "./client";

export type LifetimeFamily = "weibull" | "lognormal" | "normal" | "exponential";
export type FitPoint = [number, number];
export type FitCandidate = {
  dist_type: LifetimeFamily;
  aicc: number;
  delta_aicc: number;
  ad: number | null;
  ad_p: number | null;
  ad_reason: string | null;
  ad_replicates: number;
  ad_warn: boolean;
  selected: boolean;
  fit_method: string;
  params: Record<string, number>;
  curve: FitPoint[];
};
export type FitDiagnostics = {
  failures: number;
  suspensions: number;
  significance: number;
  selected_distribution: LifetimeFamily | null;
  recommended_distribution: LifetimeFamily;
  selected_available: boolean;
  has_prior: boolean;
  candidates: FitCandidate[];
  empirical: FitPoint[];
  unavailable: LifetimeFamily[];
};

function path(system: string, block: string) {
  return `/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}/fit-diagnostics`;
}

export async function getFitDiagnostics(system: string, block: string, mode?: string) {
  const response = await api.get<FitDiagnostics>(path(system, block), { params: { mode } });
  return response.data;
}

export async function saveFitDistribution(system: string, block: string, distribution: LifetimeFamily | null, mode?: string) {
  await api.put(path(system, block), { distribution }, { params: { mode } });
}
