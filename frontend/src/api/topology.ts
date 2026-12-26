import { api } from "./client";
import type { SystemTopology } from "../types/api";

export async function getTopology(system: string, options: { expanded?: boolean } = {}) {
  const response = await api.get<SystemTopology>(`/systems/${encodeURIComponent(system)}/topology`, {
    params: options.expanded === undefined ? undefined : { expanded: options.expanded },
  });
  return response.data;
}
