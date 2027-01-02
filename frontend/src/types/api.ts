export type User = {
  username: string;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
  username: string;
};

export type System = {
  id: string;
  name: string;
};

export type SystemReference = {
  name: string;
};

export type BlockModelType =
  | "non_repairable"
  | "replaceable"
  | "failure_modes"
  | "repairable_crow"
  | "repairable_failure_modes";

export type CrowScenario = "operational" | "rga_continued" | "rga_frozen";

export type Block = {
  name: string;
  model_type: BlockModelType;
  failure_process: string | null;
  repair_process: string | null;
  crow_scenario?: CrowScenario;
  observation_end?: number | null;
  ttf: number[];
  suspended: number[];
  repairable: boolean;
  repair_times: number[];
  repair_policy: string;
  repair_effectiveness_q: number;
  feasibility: number;
  r_max: number;
  custo_pmm: number | null;
  corrective_cost: number | null;
  codigo_bom: string | null;
  system: string;
};

export type BlockCreatePayload = {
  name: string;
  model_type?: BlockModelType;
  failure_process?: string | null;
  repair_process?: string | null;
  crow_scenario?: CrowScenario;
  observation_end?: number | null;
  ttf?: number[];
  suspended?: number[];
  repairable?: boolean;
  repair_times?: number[];
  repair_policy?: string;
  repair_effectiveness_q?: number | null;
  feasibility?: number;
  r_max?: number;
  custo_pmm?: number | null;
  corrective_cost?: number | null;
  codigo_bom?: string | null;
};

export type Gate = {
  name: string;
  type: "series" | "parallel" | "koon";
  k: number;
  system: string;
};

export type GateCreatePayload = {
  name: string;
  type: Gate["type"];
  k?: number;
};

export type CanvasPayload = {
  version: number;
  interpretation?: "canvas" | "graph";
  nodes: Array<Record<string, unknown>>;
  edges: Array<Record<string, unknown>>;
  viewport: Record<string, unknown> | null;
};

export type TopologyChild = Partial<Block> & {
  kind: "block" | "gate" | "system";
  name: string;
};

export type TopologyGate = {
  name: string;
  type: "series" | "parallel" | "koon";
  k: number;
  auto_series?: boolean;
  children: TopologyChild[];
};

export type SystemTopology = {
  root_gate: {
    name: string;
    type: "series" | "parallel" | "koon";
    k: number;
  };
  gates: Record<string, TopologyGate>;
};
