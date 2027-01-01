export type ReliabilityPoint = { time: number; reliability: number };
export type BlockReliabilityPreview = {
  points: ReliabilityPoint[];
  missionTime: number | null;
  missionReliability: number | null;
  repairable: boolean;
};

/** Read the fitted curve from the latest calculation without estimating a new model in the UI. */
export function blockReliabilityPreview(result: unknown, blockName: string): BlockReliabilityPreview | null {
  if (!result || typeof result !== "object" || Array.isArray(result)) return null;
  const calculation = result as Record<string, unknown>;
  for (const [key, repairable] of [["blocks_nr", false], ["blocks_r", true]] as const) {
    const blocks = calculation[key];
    if (!Array.isArray(blocks)) continue;
    const block = blocks.find((value) => value && typeof value === "object" && value.name === blockName);
    if (!block || !Array.isArray(block.life_curve)) continue;
    const points: ReliabilityPoint[] = [];
    for (const row of block.life_curve) {
      if (!Array.isArray(row) || row.length < 2) continue;
      const [time, reliability] = row;
      if (typeof time !== "number" || !Number.isFinite(time) || time < 0 ||
          typeof reliability !== "number" || !Number.isFinite(reliability) || reliability < 0 || reliability > 1) continue;
      if (points.length && time <= points[points.length - 1].time) continue;
      points.push({ time, reliability });
    }
    if (points.length < 2) return null;
    const missionTime = typeof calculation.t === "number" && Number.isFinite(calculation.t) && calculation.t >= 0 ? calculation.t : null;
    const missionReliability = typeof block.R_t === "number" && Number.isFinite(block.R_t) && block.R_t >= 0 && block.R_t <= 1 ? block.R_t : null;
    return { points, missionTime, missionReliability, repairable };
  }
  return null;
}
