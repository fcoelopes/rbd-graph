import type { Edge, Node } from "@xyflow/react";
import type { Block, CanvasPayload, Gate, SystemReference, SystemTopology } from "../types/api";

export type SystemVisual = {
  name: string;
};

export type RbdNodeData = {
  label: string;
  subtitle: string;
  entityType: "block" | "gate" | "system" | "systemRef";
  raw: Block | Gate | SystemVisual | SystemReference;
  parentGate?: string;
  inputCount?: number;
  onAddGateToGate?: (gate: Gate, type: Gate["type"]) => void;
  onAddBlock?: (gate: Gate) => void;
  addBlockDisabled?: boolean;
  onAddGate?: (type: Gate["type"]) => void;
  addGateDisabled?: boolean;
  onAddGateFromGate?: (gate: Gate, type: Gate["type"]) => void;
  addGateSide?: "left" | "right" | null;
  minWidth?: number;
  minHeight?: number;
};

export type RbdFlowNode = Node<RbdNodeData>;

export function graphToGroupedFlow(
  systemName: string,
  blocks: Block[],
  gates: Gate[],
  canvas?: CanvasPayload,
  topology?: SystemTopology | null,
) {
  // Flat canvas coordinates cannot be reused as positions within gate and system frames.
  const groupedCanvas = (canvas?.nodes || []).some((node) => node.type === "systemFrame");
  const savedNodes = new Map(
    ((canvas?.version ?? 0) >= 3 && groupedCanvas ? canvas?.nodes || [] : []).map((node) => [String(node.id), node]),
  );
  const savedEdges = ((canvas?.edges || []) as unknown as Edge[]).filter(
    (edge) => typeof edge.source === "string" && typeof edge.target === "string",
  );
  const blockByName = new Map(blocks.map((block) => [block.name, block]));
  const gateByName = new Map(gates.map((gate) => [gate.name, gate]));

  if (topology) {
    const flow = topologyToFlow(systemName, topology, blockByName, gateByName, savedNodes);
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

  const savedGateEdges = savedEdges.filter(
    (edge) =>
      typeof edge.id === "string" &&
      typeof edge.source === "string" &&
      typeof edge.target === "string" &&
      isGateToGateEdge(edge),
  );

  addSystemFrame(systemName, nodes, savedNodes);

  return { nodes, edges: savedGateEdges };
}

const BLOCK_W = 196;
const BLOCK_H = 116;
const SERIES_GAP = 52;
const STACK_GAP = 28;
const GATE_PAD_X = 34;
const GATE_PAD_Y = 30;
const GATE_HEADER_H = 42;
const START_X = 120;
const START_Y = 90;
const SYSTEM_PAD_X = 44;
const SYSTEM_PAD_Y = 54;
const SYSTEM_HEADER_H = 44;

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

type SystemPlan = {
  kind: "system";
  system: SystemReference;
  width: number;
  height: number;
};

type ChildPlan = GatePlan | BlockPlan | SystemPlan;

function topologyToFlow(
  systemName: string,
  topology: SystemTopology,
  blocks: Map<string, Block>,
  gates: Map<string, Gate>,
  savedNodes: Map<string, Record<string, unknown>>,
): { nodes: RbdFlowNode[]; edges: Edge[] } {
  const nodes: RbdFlowNode[] = [];
  const edges: Edge[] = [];
  const plannedGates = new Set<string>();
  const plannedBlocks = new Set<string>();

  const rootName = topology.root_gate.name;
  const root = topology.gates[rootName];
  const seriesSteps = root?.auto_series && root.type === "series"
    ? flattenAutoSeries(rootName)
    : [];
  let rootHeight = 0;
  if (seriesSteps.length) {
    let x = START_X;
    let previousGate: string | null = null;
    for (const gateName of seriesSteps) {
      const plan = buildGatePlan(gateName);
      placeGate(plan, x, START_Y);
      const placed = nodes.find((node) => node.id === `gate:${gateName}`);
      x = (placed?.position.x ?? x) + numericStyleValue(placed?.style?.width, plan.width) + SERIES_GAP;
      rootHeight = Math.max(rootHeight, plan.height);
      if (previousGate) pushGateLink(previousGate, gateName);
      previousGate = gateName;
    }
  } else {
    const rootPlan = buildGatePlan(rootName);
    placeGate(rootPlan, START_X, START_Y);
    rootHeight = rootPlan.height;
  }

  let orphanY = START_Y + rootHeight + STACK_GAP;
  [...blocks.values()].sort(byName).forEach((block) => {
    if (plannedBlocks.has(block.name)) return;
    pushBlockNode(block, START_X, orphanY);
    orphanY += blockDimensions(block).height + STACK_GAP;
  });
  [...gates.values()].sort(byName).forEach((gate) => {
    if (plannedGates.has(gate.name)) return;
    const plan = buildGatePlan(gate.name);
    placeGate(plan, START_X, orphanY);
    orphanY += plan.height + STACK_GAP;
  });

  addSystemFrame(systemName, nodes, savedNodes);

  return { nodes, edges };

  function flattenAutoSeries(gateName: string, visiting = new Set<string>()): string[] {
    if (visiting.has(gateName)) return [];
    const item = topology.gates[gateName];
    if (!item?.auto_series || item.type !== "series") return [gateName];
    plannedGates.add(gateName);
    const next = new Set(visiting);
    next.add(gateName);
    return item.children
      .filter((child) => child.kind === "gate" && topology.gates[child.name])
      .flatMap((child) => flattenAutoSeries(child.name, next));
  }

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
        children.push({ kind: "block", block, ...blockDimensions(block) });
        return;
      }

      if (child.kind === "gate") {
        if (!topology.gates[child.name]) return;
        pushGateLink(child.name, gate.name);
        return;
      }

      if (child.kind === "system") {
        children.push({ kind: "system", system: { name: child.name }, ...systemRefDimensions(child.name) });
      }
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
      position: readNestedPosition(savedNodes.get(id), parentId, { x, y }),
      parentId,
      extent: parentId ? "parent" : undefined,
      data: {
        label: plan.gate.name,
        subtitle: plan.gate.type === "koon" ? `${plan.gate.k}/n` : plan.gate.type,
        entityType: "gate",
        raw: plan.gate,
        minWidth: 240,
        minHeight: 126,
      },
      style: readNodeSize(savedNodes.get(id), plan.width, plan.height, 240, 126),
    });

    const childPositions = childLayoutPositions(plan);
    plan.children.forEach((child, index) => {
      const pos = childPositions[index];
      const childId = childNodeId(child, plan.gate.name);
      if (child.kind === "block") {
        pushBlockNode(child.block, pos.x, pos.y, id);
      } else if (child.kind === "system") {
        pushSystemRefNode(child.system, plan.gate.name, pos.x, pos.y, id);
      } else {
        placeGate(child, pos.x, pos.y, id);
      }

      if (plan.gate.type === "series" && index > 0) {
        const previous = plan.children[index - 1];
        const previousId = childNodeId(previous, plan.gate.name);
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
    const id = `block:${block.name}`;
    const dimensions = blockDimensions(block);
    nodes.push({
      id,
      type: "block",
      position: readNestedPosition(savedNodes.get(id), parentId, { x, y }),
      parentId,
      extent: parentId ? "parent" : undefined,
      style: {
        width: dimensions.width,
        height: dimensions.height,
      },
      data: {
        label: block.name,
        subtitle: block.model_type,
        entityType: "block",
        raw: block,
        parentGate: parentId?.startsWith("gate:") ? parentId.slice(5) : undefined,
      },
    });
  }

  function pushSystemRefNode(systemRef: SystemReference, parentGate: string, x: number, y: number, parentId?: string) {
    const id = systemRefNodeId(systemRef.name, parentGate);
    const dimensions = systemRefDimensions(systemRef.name);
    nodes.push({
      id,
      type: "systemRef",
      position: readNestedPosition(savedNodes.get(id), parentId, { x, y }),
      parentId,
      extent: parentId ? "parent" : undefined,
      style: dimensions,
      data: {
        label: systemRef.name,
        subtitle: "UNIAO",
        entityType: "systemRef",
        raw: systemRef,
      },
    });
  }

  function pushGateLink(sourceGate: string, targetGate: string) {
    const source = `gate:${sourceGate}`;
    const target = `gate:${targetGate}`;
    if (edges.some((edge) => edge.source === source && edge.target === target)) return;
    edges.push({
      id: `${source}->${target}`,
      source,
      target,
      type: "smoothstep",
    });
  }
}

function childNodeId(child: ChildPlan, parentGate: string) {
  if (child.kind === "block") return `block:${child.block.name}`;
  if (child.kind === "system") return systemRefNodeId(child.system.name, parentGate);
  return `gate:${child.gate.name}`;
}

function blockDimensions(block: Block) {
  const estimatedWidth = 32 + block.name.length * 8;
  const width = Math.max(BLOCK_W, Math.min(240, estimatedWidth));
  return {
    width,
    height: estimatedWidth > 240 ? 132 : BLOCK_H,
  };
}

function systemRefDimensions(name: string) {
  const estimatedWidth = 40 + name.length * 8;
  return {
    width: Math.max(BLOCK_W, Math.min(260, estimatedWidth)),
    height: BLOCK_H,
  };
}

function systemRefNodeId(systemName: string, parentGate: string) {
  return `system-ref:${parentGate}:${systemName}`;
}

function byName(left: { name: string }, right: { name: string }) {
  return left.name.localeCompare(right.name);
}

function addSystemFrame(
  systemName: string,
  nodes: RbdFlowNode[],
  savedNodes?: Map<string, Record<string, unknown>>,
) {
  const framedNodes = nodes.filter((node) => node.type !== "systemFrame" && !node.parentId);
  const systemId = `system:${systemName}`;
  const savedSystem = savedNodes?.get(systemId);
  const hasChildren = framedNodes.length > 0;
  const bounds = hasChildren
    ? framedNodes.reduce(
        (acc, node) => {
          const width = numericStyleValue(node.style?.width, 180);
          const height = numericStyleValue(node.style?.height, 100);
          return {
            minX: Math.min(acc.minX, node.position.x),
            minY: Math.min(acc.minY, node.position.y),
            maxX: Math.max(acc.maxX, node.position.x + width),
            maxY: Math.max(acc.maxY, node.position.y + height),
          };
        },
        { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity },
      )
    : {
        minX: START_X,
        minY: START_Y,
        maxX: START_X + 420,
        maxY: START_Y + 240,
      };
  const calculatedPosition = {
    x: bounds.minX - SYSTEM_PAD_X,
    y: bounds.minY - SYSTEM_HEADER_H - SYSTEM_PAD_Y / 2,
  };
  const systemPosition = readPosition(savedSystem, calculatedPosition);
  const calculatedWidth = bounds.maxX - systemPosition.x + SYSTEM_PAD_X;
  const calculatedHeight = bounds.maxY - systemPosition.y + SYSTEM_HEADER_H + SYSTEM_PAD_Y / 2;
  const systemSize = readNodeSize(savedSystem, calculatedWidth, calculatedHeight, 320, 180);

  framedNodes.forEach((node) => {
    node.position = {
      x: node.position.x - systemPosition.x,
      y: node.position.y - systemPosition.y,
    };
    node.parentId = systemId;
    node.extent = "parent";
  });

  nodes.unshift({
    id: systemId,
    type: "systemFrame",
    position: systemPosition,
    selectable: true,
    draggable: false,
    data: {
      label: systemName,
      subtitle: "SISTEMA",
      entityType: "system",
      raw: { name: systemName },
      minWidth: 320,
      minHeight: 180,
    },
    style: {
      ...systemSize,
      zIndex: -1,
    },
  });
}

function numericStyleValue(value: unknown, fallback: number) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function readNodeSize(
  raw: Record<string, unknown> | undefined,
  defaultWidth: number,
  defaultHeight: number,
  minWidth = defaultWidth,
  minHeight = defaultHeight,
) {
  const style = raw?.style as Record<string, unknown> | undefined;
  const savedWidth = numericStyleValue(style?.width, defaultWidth);
  const savedHeight = numericStyleValue(style?.height, defaultHeight);
  return {
    width: Math.max(minWidth, defaultWidth, savedWidth),
    height: Math.max(minHeight, defaultHeight, savedHeight),
  };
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

function readNestedPosition(
  raw: Record<string, unknown> | undefined,
  parentId: string | undefined,
  fallback: { x: number; y: number },
) {
  if (parentId && raw?.parentId !== parentId) return fallback;
  return readPosition(raw, fallback);
}
