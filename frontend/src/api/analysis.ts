import { api } from "./client";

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
