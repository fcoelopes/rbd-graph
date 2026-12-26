import { api } from "./client";

export type SimulationParams = {
  T_missao: number;
  n_sim: number;
  n_points: number;
  confidence: number;
  n_workers: number;
  seed?: number;
};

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

export async function downloadReport(system: string, t: number, ramParams?: SimulationParams) {
  const response = await api.get<Blob>(`/systems/${encodeURIComponent(system)}/report`, {
    params: {
      t,
      ...(ramParams ?? {}),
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
