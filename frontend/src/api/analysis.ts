import { api } from "./client";

export type SimulationParams = {
  T_missao: number;
  n_sim: number;
  n_points: number;
  confidence: number;
  n_workers: number;
  seed?: number;
};

export type ArincICParams = {
  t: number;
  mtbf_target: number;
  f_max: number;
};

export type ArincICBlock = {
  name: string;
  ic: number;
  feasibility: number;
  weight: number;
  excluded: boolean;
  mtbf_current: number;
  mtbf_target: number | null;
  mtbf_gap: number | null;
  R_current: number;
  R_target: number | null;
  delta_R: number | null;
  capex_signal: boolean;
  pm_interpretation: string;
  project_interpretation: string;
};

export type ArincICResponse = {
  system: string;
  t: number;
  feasibility_threshold: number;
  mtbf_system_req: number;
  R_system: number;
  R_system_allocated: number;
  blocks_active: ArincICBlock[];
  blocks_excluded: ArincICBlock[];
  method_note: string;
};

export type MaintenanceCostParams = {
  block: string;
};

export type MaintenanceCostResponse = MaintenanceCostParams & {
  preventive_cost: number;
  corrective_cost: number;
  model_type: string;
  distribution: string;
  policy: "preventive" | "run_to_failure";
  optimal_interval: number | null;
  method?: "wara_infinity";
  recommended_strategy?: "static" | "failure_limit" | "run_to_failure";
  optimal_virtual_age?: number | null;
  static_interval?: number | null;
  static_cost_rate?: number;
  failure_limit_age?: number | null;
  failure_limit_cost_rate?: number;
  repair_effectiveness_q?: number;
  grid_relative_difference?: number;
  parameter_source?: string;
  max_interval: number;
  mttf: number;
  run_to_failure_rate: number;
  savings_percent: number;
  minimum_cost_rate: number;
  at_horizon_limit: boolean;
  curve: Array<{ interval: number; cost_rate: number }>;
  method_note: string;
};

export async function runMaintenanceCost(system: string, params: MaintenanceCostParams) {
  const response = await api.get<MaintenanceCostResponse>(`/systems/${encodeURIComponent(system)}/maintenance-cost`, { params });
  return response.data;
}

export async function runArincIC(system: string, params: ArincICParams) {
  const response = await api.get<ArincICResponse>(`/systems/${encodeURIComponent(system)}/arinc-ic`, { params });
  return response.data;
}

export async function runCalc(system: string, t: number, bx = 10) {
  const response = await api.get(`/systems/${encodeURIComponent(system)}/calc`, {
    params: { t, bx },
  });
  return response.data;
}

export async function getSummary(system: string, t: number) {
  const response = await api.get(`/systems/${encodeURIComponent(system)}/summary`, {
    params: { t },
  });
  return response.data;
}

export async function runSimulation(system: string, params: SimulationParams) {
  const response = await api.get(`/systems/${encodeURIComponent(system)}/simulate`, { params });
  return response.data;
}

export async function downloadReport(system: string, t: number, ramParams?: SimulationParams, arincParams?: ArincICParams, maintenanceParams?: MaintenanceCostParams) {
  const response = await api.get<Blob>(`/systems/${encodeURIComponent(system)}/report`, {
    params: {
      t,
      ...(ramParams ?? {}),
      ...(arincParams ? { mtbf_target: arincParams.mtbf_target, f_max: arincParams.f_max } : {}),
      ...(maintenanceParams ? { maintenance_block: maintenanceParams.block } : {}),
    },
    responseType: "blob",
  });
  const disposition = response.headers["content-disposition"];
  return {
    blob: response.data,
    filename: filenameFromDisposition(disposition) || `${system}_t${Math.round(t)}.pdf`,
  };
}

function filenameFromDisposition(disposition: unknown) {
  if (typeof disposition !== "string") return "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  return match?.[1] || "";
}
