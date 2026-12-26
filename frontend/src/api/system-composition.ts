import { api } from "./client";

export async function connectSystemToGate(system: string, childSystem: string, gate: string) {
  await api.post(
    `/systems/${encodeURIComponent(system)}/systems/${encodeURIComponent(childSystem)}/connect`,
    { gate },
  );
}
