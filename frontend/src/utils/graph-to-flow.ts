import type { Edge, Node } from "@xyflow/react";
import type { Block, CanvasPayload, Gate, SystemReference, SystemTopology } from "../types/api";

export type SystemVisual = { name: string };
export type RbdNodeData = {
  label: string;
  subtitle: string;
  entityType: "block" | "gate" | "junction" | "system" | "systemRef";
  raw: Block | Gate | SystemVisual | SystemReference;
  parentGate?: string;
  inputCount?: number;
  onAddBlock?: (gate: Gate) => void;
  addBlockDisabled?: boolean;
  onAddGate?: (type: Gate["type"]) => void;
  addGateDisabled?: boolean;
  onAddGateFromGate?: (gate: Gate, type: Gate["type"]) => void;
  onAddGateToGate?: (gate: Gate, type: Gate["type"]) => void;
  addGateSide?: "left" | "right" | null;
  minWidth?: number;
  minHeight?: number;
};
export type RbdFlowNode = Node<RbdNodeData>;

const BLOCK_H = 84;
const BLOCK_CARD_H = 116;
const SERIES_GAP = 70;
const BRANCH_GAP = 88;
const START_X = 120;
const START_Y = 90;

type Point = { x: number; y: number };
type Plan = { width: number; height: number; inputs: string[]; output: string | null };

export function nextSeriesInsertionSource(topology: SystemTopology): string {
  const rootName = topology.root_gate.name;
  const root = topology.gates[rootName];
  const lastChild = root?.children[root.children.length - 1];
  return root?.auto_series && lastChild?.kind === "gate" ? lastChild.name : rootName;
}

/** Domain topology determines connections. Canvas JSON only supplies positions and viewport. */
export function graphToFlow(
  systemName: string,
  blocks: Block[],
  gates: Gate[],
  canvas?: CanvasPayload,
  topology?: SystemTopology | null,
  view: "edit" | "compact" = "edit",
): { nodes: RbdFlowNode[]; edges: Edge[] } {
  const compact = view === "compact";
  const GATE_W = compact ? 147 : 200;
  const GATE_H = compact ? BLOCK_H : 190;
  const saved = new Map(
    ((canvas?.version ?? 0) >= 3 ? canvas?.nodes || [] : []).map((node) => [String(node.id), node]),
  );
  const nodes: RbdFlowNode[] = [];
  const edges: Edge[] = [];
  const blockByName = new Map(blocks.map((block) => [block.name, block]));
  const gateByName = new Map(gates.map((gate) => [gate.name, gate]));
  const usedBlocks = new Set<string>();
  const usedGates = new Set<string>();
  const edgeIds = new Set<string>();

  function addEdge(source: string, target: string) {
    if (source === target || !source || !target) return;
    const id = `internal:${source}->${target}`;
    if (edgeIds.has(id)) return;
    edgeIds.add(id);
    edges.push({ id, source, target, type: "smoothstep" });
  }

  function position(id: string, fallback: Point): Point {
    const raw = saved.get(id);
    // Parent-relative coordinates from the old frame layout cannot be reused.
    if (compact || raw?.parentId) return fallback;
    const value = raw?.position as Partial<Point> | undefined;
    return typeof value?.x === "number" && Number.isFinite(value.x) &&
      typeof value.y === "number" && Number.isFinite(value.y) ? { x: value.x, y: value.y } : fallback;
  }

  function blockSize(block: Block) {
    return { width: Math.max(196, Math.min(260, 32 + block.name.length * 8)), height: BLOCK_CARD_H };
  }

  function addBlock(block: Block, at: Point, parentGate?: string): Plan {
    const id = `block:${block.name}`;
    const size = blockSize(block);
    nodes.push({
      id, type: "block", position: position(id, at), style: size,
      data: { label: block.name, subtitle: block.model_type, entityType: "block", raw: block, parentGate },
    });
    usedBlocks.add(block.name);
    return { ...size, inputs: [id], output: id };
  }

  function addSystemRef(name: string, parentGate: string, at: Point): Plan {
    const id = `system-ref:${parentGate}:${name}`;
    const size = { width: Math.max(147, Math.min(260, 40 + name.length * 8)), height: BLOCK_H };
    nodes.push({
      id, type: "systemRef", position: position(id, at), style: size,
      data: { label: name, subtitle: "UNIAO", entityType: "systemRef", raw: { name }, parentGate },
    });
    return { ...size, inputs: [id], output: id };
  }

  function measure(name: string, visiting = new Set<string>()): { width: number; height: number } {
    if (!topology || visiting.has(name)) return { width: GATE_W, height: GATE_H };
    const item = topology.gates[name];
    if (!item) return { width: GATE_W, height: GATE_H };
    const next = new Set(visiting);
    next.add(name);
    const children = item.children.map((child) => {
      if (child.kind === "block") return blockSize(blockByName.get(child.name) || { name: child.name } as Block);
      if (child.kind === "system") return { width: Math.max(147, Math.min(260, 40 + child.name.length * 8)), height: BLOCK_H };
      return measure(child.name, next);
    });
    if (!children.length) return { width: GATE_W, height: GATE_H };
    if ((compact || item.auto_series) && item.type === "series") return {
      width: children.reduce((sum, child) => sum + child.width, 0) + SERIES_GAP * (children.length - 1),
      height: Math.max(...children.map((child) => child.height)),
    };
    if (item.type === "series") return {
      width: children.reduce((sum, child) => sum + child.width, 0) + SERIES_GAP * children.length + GATE_W,
      height: Math.max(GATE_H, ...children.map((child) => child.height)),
    };
    return {
      width: Math.max(...children.map((child) => child.width)) + SERIES_GAP + GATE_W,
      height: Math.max(GATE_H, children.reduce((sum, child) => sum + child.height, 0) + BRANCH_GAP * (children.length - 1)),
    };
  }

  function placeGate(name: string, at: Point, parentGate?: string): Plan {
    const gateTopology = topology?.gates[name];
    const gate = gateByName.get(name) || {
      name, type: gateTopology?.type || "series", k: gateTopology?.k || 1, system: systemName,
    } as Gate;
    const size = measure(name);
    usedGates.add(name);
    const children = gateTopology?.children || [];
    const childPlans: Plan[] = [];
    if (gate.type === "series") {
      let x = at.x;
      for (const child of children) {
        const measured = child.kind === "gate" ? measure(child.name) :
          child.kind === "block" ? blockSize(blockByName.get(child.name) || { name: child.name } as Block) :
          { width: Math.max(147, Math.min(260, 40 + child.name.length * 8)), height: BLOCK_H };
        childPlans.push(placeChild(child, { x, y: at.y + (size.height - measured.height) / 2 }, name));
        x += measured.width + SERIES_GAP;
      }
    } else {
      let y = at.y;
      const branchWidth = size.width - SERIES_GAP - GATE_W;
      for (const child of children) {
        const measured = child.kind === "gate" ? measure(child.name) :
          child.kind === "block" ? blockSize(blockByName.get(child.name) || { name: child.name } as Block) :
          { width: Math.max(147, Math.min(260, 40 + child.name.length * 8)), height: BLOCK_H };
        childPlans.push(placeChild(child, { x: at.x + branchWidth - measured.width, y }, name));
        y += measured.height + BRANCH_GAP;
      }
    }
    if ((compact || gateTopology?.auto_series) && gate.type === "series" && childPlans.length) {
      childPlans.forEach((child, index) => {
        const next = childPlans[index + 1];
        if (child.output && next) next.inputs.forEach((input) => addEdge(child.output!, input));
      });
      return { ...size, inputs: childPlans[0].inputs, output: childPlans[childPlans.length - 1].output };
    }
    const id = `gate:${name}`;
    const gateAt = {
      x: at.x + size.width - GATE_W,
      y: at.y + (size.height - GATE_H) / 2,
    };
    nodes.push({
      id, type: "gate", position: position(id, gateAt),
      style: { width: GATE_W, height: GATE_H },
      data: {
        label: name, subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
        entityType: "gate", raw: gate, parentGate, inputCount: children.length,
      },
    });
    if (gate.type === "series") {
      childPlans.forEach((child, index) => {
        const next = childPlans[index + 1];
        if (child.output && next) next.inputs.forEach((input) => addEdge(child.output!, input));
      });
      const last = childPlans[childPlans.length - 1];
      if (last?.output) addEdge(last.output, id);
    } else {
      childPlans.forEach((child) => { if (child.output) addEdge(child.output, id); });
    }
    return {
      ...size,
      inputs: gate.type === "series" && childPlans.length ? childPlans[0].inputs : childPlans.length
        ? childPlans.flatMap((child) => child.inputs) : [id],
      output: id,
    };
  }

  function placeChild(child: { kind: string; name: string }, at: Point, parentGate: string): Plan {
    if (child.kind === "gate") return placeGate(child.name, at, parentGate);
    if (child.kind === "system") return addSystemRef(child.name, parentGate, at);
    const block = blockByName.get(child.name);
    return block ? addBlock(block, at, parentGate) : { width: 0, height: 0, inputs: [], output: null };
  }

  if (topology?.gates[topology.root_gate.name]) placeGate(topology.root_gate.name, { x: START_X, y: START_Y });
  const mainBottom = nodes.reduce((bottom, node) =>
    Math.max(bottom, node.position.y + (Number(node.style?.height) || BLOCK_H)), START_Y);
  let orphanY = mainBottom + BRANCH_GAP;
  for (const block of [...blocks].sort(byName)) {
    if (usedBlocks.has(block.name)) continue;
    addBlock(block, { x: START_X, y: orphanY });
    orphanY += BLOCK_H + BRANCH_GAP;
  }
  for (const gate of [...gates].sort(byName)) {
    if (usedGates.has(gate.name)) continue;
    const plan = placeGate(gate.name, { x: START_X, y: orphanY });
    orphanY += plan.height + BRANCH_GAP;
  }
  if (!topology) {
    const ids = new Set(nodes.map((node) => node.id));
    for (const edge of canvas?.edges || []) {
      if (typeof edge.source === "string" && typeof edge.target === "string" &&
        ids.has(edge.source) && ids.has(edge.target)) addEdge(edge.source, edge.target);
    }
  }
  return { nodes, edges };
}

function byName(left: { name: string }, right: { name: string }) {
  return left.name.localeCompare(right.name);
}
