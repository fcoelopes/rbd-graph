export type User = {
  username: string;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
  username: string;
};

export type System = {
  name: string;
};

export type BlockModelType =
  | "non_repairable"
  | "replaceable"
  | "failure_modes"
  | "repairable_crow"
  | "repairable_failure_modes";

export type Block = {
  name: string;
  model_type: BlockModelType;
  failure_process: string | null;
  repair_process: string | null;
  ttf: number[];
  suspended: number[];
  repairable: boolean;
  repair_times: number[];
  repair_policy: string;
  repair_effectiveness_q: number;
  feasibility: number;
  r_max: number;
  custo_pmm: number | null;
  codigo_bom: string | null;
  system: string;
};

export type Gate = {
  name: string;
  type: "series" | "parallel" | "koon";
  k: number;
  system: string;
};

export type CanvasPayload = {
  version: number;
  nodes: Array<Record<string, unknown>>;
  edges: Array<Record<string, unknown>>;
  viewport: Record<string, unknown> | null;
};

export type TopologyChild = {
  kind: "block" | "gate";
  name: string;
};

export type TopologyGate = {
  name: string;
  type: "series" | "parallel" | "koon";
  k: number;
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
