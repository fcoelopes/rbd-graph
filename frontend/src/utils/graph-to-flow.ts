import type { Edge, Node } from "@xyflow/react";
import type { Block, CanvasPayload, Gate, SystemTopology } from "../types/api";

export type RbdNodeData = {
  label: string;
  subtitle: string;
  entityType: "block" | "gate";
  raw: Block | Gate;
};

export type RbdFlowNode = Node<RbdNodeData>;

export function graphToFlow(blocks: Block[], gates: Gate[], canvas?: CanvasPayload, topology?: SystemTopology | null) {
  const savedNodes = new Map((canvas?.nodes || []).map((node) => [String(node.id), node]));
  const blockByName = new Map(blocks.map((block) => [block.name, block]));
  const gateByName = new Map(gates.map((gate) => [gate.name, gate]));

  if (topology) {
    const flow = topologyToFlow(topology, blockByName, gateByName);
    return {
      nodes: flow.nodes,
      edges: flow.edges,
    };
  }

  const nodes: RbdFlowNode[] = [];

  blocks.forEach((block, index) => {
    const id = `block:${block.name}`;
    const saved = savedNodes.get(id);
    nodes.push({
      id,
      type: "block",
      position: readPosition(saved, { x: 280, y: 120 + index * 120 }),
      data: {
        label: block.name,
        subtitle: block.model_type,
        entityType: "block",
        raw: block,
      },
    });
  });

  gates.forEach((gate, index) => {
    const id = `gate:${gate.name}`;
    const saved = savedNodes.get(id);
    nodes.push({
      id,
      type: "gate",
      position: readPosition(saved, { x: 620, y: 140 + index * 120 }),
      data: {
        label: gate.name,
        subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
        entityType: "gate",
        raw: gate,
      },
    });
  });

  const savedEdges = ((canvas?.edges || []) as unknown as Edge[]).filter(
    (edge) =>
      typeof edge.id === "string" &&
      typeof edge.source === "string" &&
      typeof edge.target === "string" &&
      isGateToGateEdge(edge),
  );

  return { nodes, edges: savedEdges };
}

const BLOCK_W = 160;
const BLOCK_H = 84;
const SERIES_GAP = 52;
const STACK_GAP = 28;
const GATE_PAD_X = 34;
const GATE_PAD_Y = 30;
const GATE_HEADER_H = 42;
const START_X = 120;
const START_Y = 90;

type GatePlan = {
  kind: "gate";
  gate: Gate;
  children: ChildPlan[];
  width: number;
  height: number;
};

type BlockPlan = {
  kind: "block";
  block: Block;
  width: number;
  height: number;
};

type ChildPlan = GatePlan | BlockPlan;

function topologyToFlow(
  topology: SystemTopology,
  blocks: Map<string, Block>,
  gates: Map<string, Gate>,
): { nodes: RbdFlowNode[]; edges: Edge[] } {
  const nodes: RbdFlowNode[] = [];
  const edges: Edge[] = [];
  const plannedGates = new Set<string>();
  const plannedBlocks = new Set<string>();

  const rootPlan = buildGatePlan(topology.root_gate.name);
  placeGate(rootPlan, START_X, START_Y);

  let orphanY = START_Y + rootPlan.height + STACK_GAP;
  blocks.forEach((block) => {
    if (plannedBlocks.has(block.name)) return;
    pushBlockNode(block, START_X, orphanY);
    orphanY += BLOCK_H + STACK_GAP;
  });
  gates.forEach((gate) => {
    if (plannedGates.has(gate.name)) return;
    const plan = buildGatePlan(gate.name);
    placeGate(plan, START_X, orphanY);
    orphanY += plan.height + STACK_GAP;
  });

  return { nodes, edges };

  function buildGatePlan(gateName: string): GatePlan {
    const topologicalGate = topology.gates[gateName];
    const gate = gates.get(gateName) || topologyGateToGate(topologicalGate, gateName);
    plannedGates.add(gate.name);

    const children: ChildPlan[] = [];
    (topologicalGate?.children || []).forEach((child) => {
      if (child.kind === "block") {
        const block = blocks.get(child.name);
        if (!block) return;
        plannedBlocks.add(block.name);
        children.push({ kind: "block", block, width: BLOCK_W, height: BLOCK_H });
        return;
      }

      if (!topology.gates[child.name]) return;
      children.push(buildGatePlan(child.name));
    });

    const content = measureChildren(gate.type, children);
    return {
      kind: "gate",
      gate,
      children,
      width: Math.max(240, content.width + GATE_PAD_X * 2),
      height: Math.max(126, content.height + GATE_HEADER_H + GATE_PAD_Y * 2),
    };
  }

  function placeGate(plan: GatePlan, x: number, y: number, parentId?: string) {
    const id = `gate:${plan.gate.name}`;
    nodes.push({
      id,
      type: "gateFrame",
      position: { x, y },
      parentId,
      extent: parentId ? "parent" : undefined,
      data: {
        label: plan.gate.name,
        subtitle: plan.gate.type === "koon" ? `${plan.gate.k}/n` : plan.gate.type,
        entityType: "gate",
        raw: plan.gate,
      },
      style: {
        width: plan.width,
        height: plan.height,
      },
    });

    const childPositions = childLayoutPositions(plan);
    plan.children.forEach((child, index) => {
      const pos = childPositions[index];
      const childId = child.kind === "block" ? `block:${child.block.name}` : `gate:${child.gate.name}`;
      if (child.kind === "block") {
        pushBlockNode(child.block, pos.x, pos.y, id);
      } else {
        placeGate(child, pos.x, pos.y, id);
      }

      if (plan.gate.type === "series" && index > 0) {
        const previous = plan.children[index - 1];
        const previousId = previous.kind === "block" ? `block:${previous.block.name}` : `gate:${previous.gate.name}`;
        edges.push({
          id: `internal:${previousId}->${childId}`,
          source: previousId,
          target: childId,
          type: "smoothstep",
        });
      }
    });
  }

  function childLayoutPositions(plan: GatePlan) {
    const content = measureChildren(plan.gate.type, plan.children);
    const originX = GATE_PAD_X + Math.max(0, (plan.width - GATE_PAD_X * 2 - content.width) / 2);
    const contentTop = GATE_HEADER_H + GATE_PAD_Y;
    const availableHeight = plan.height - GATE_HEADER_H - GATE_PAD_Y * 2;
    const originY = contentTop + Math.max(0, (availableHeight - content.height) / 2);

    if (plan.gate.type === "series") {
      let x = originX;
      return plan.children.map((child) => {
        const pos = { x, y: originY + Math.max(0, (content.height - child.height) / 2) };
        x += child.width + SERIES_GAP;
        return pos;
      });
    }

    let y = originY;
    return plan.children.map((child) => {
      const pos = { x: originX + Math.max(0, (content.width - child.width) / 2), y };
      y += child.height + STACK_GAP;
      return pos;
    });
  }

  function pushBlockNode(block: Block, x: number, y: number, parentId?: string) {
    nodes.push({
      id: `block:${block.name}`,
      type: "block",
      position: { x, y },
      parentId,
      extent: parentId ? "parent" : undefined,
      style: {
        width: BLOCK_W,
        height: BLOCK_H,
      },
      data: {
        label: block.name,
        subtitle: block.model_type,
        entityType: "block",
        raw: block,
      },
    });
  }
}

function measureChildren(gateType: Gate["type"], children: ChildPlan[]) {
  if (children.length === 0) return { width: BLOCK_W, height: BLOCK_H };
  if (gateType === "series") {
    return {
      width: children.reduce((sum, child) => sum + child.width, 0) + SERIES_GAP * (children.length - 1),
      height: Math.max(...children.map((child) => child.height)),
    };
  }
  return {
    width: Math.max(...children.map((child) => child.width)),
    height: children.reduce((sum, child) => sum + child.height, 0) + STACK_GAP * (children.length - 1),
  };
}

function topologyGateToGate(gate: SystemTopology["gates"][string] | undefined, fallbackName: string): Gate {
  return {
    name: gate?.name || fallbackName,
    type: gate?.type || "series",
    k: gate?.k || 1,
    system: "",
  };
}

function isGateToGateEdge(edge: Edge) {
  return edge.source.startsWith("gate:") && edge.target.startsWith("gate:");
}

function readPosition(raw: Record<string, unknown> | undefined, fallback: { x: number; y: number }) {
  const position = raw?.position as { x?: unknown; y?: unknown } | undefined;
  return {
    x: typeof position?.x === "number" ? position.x : fallback.x,
    y: typeof position?.y === "number" ? position.y : fallback.y,
  };
}
