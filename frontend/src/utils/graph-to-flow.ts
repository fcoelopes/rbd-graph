import type { Edge, Node } from "@xyflow/react";
import type { Block, CanvasPayload, Gate, SystemTopology, TopologyGate } from "../types/api";

export type RbdNodeData = {
  label: string;
  subtitle: string;
  entityType: "block" | "gate" | "gate-frame";
  raw: Block | Gate | TopologyGate;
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
      edges: topologyToEdges(topology),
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
const GATE_W = 180;
const GATE_H = 104;
const X_GAP = 210;
const Y_GAP = 28;
const FRAME_PAD_X = 34;
const FRAME_PAD_Y = 30;
const START_X = 160;
const START_Y = 110;

type LayoutBox = {
  x: number;
  y: number;
  width: number;
  height: number;
  centerY: number;
};

function topologyToFlow(
  topology: SystemTopology,
  blocks: Map<string, Block>,
  gates: Map<string, Gate>,
): { nodes: RbdFlowNode[] } {
  const nodes: RbdFlowNode[] = [];
  const visited = new Set<string>();

  function layoutGate(gateName: string, x: number, y: number): LayoutBox {
    const topologicalGate = topology.gates[gateName];
    const gate = gates.get(gateName) || topologyGateToGate(topologicalGate);
    visited.add(gateName);

    if (!topologicalGate || topologicalGate.children.length === 0) {
      pushGateNode(gate, x, y);
      return { x, y, width: GATE_W, height: GATE_H, centerY: y + GATE_H / 2 };
    }

    let cursorY = y;
    const childBoxes: LayoutBox[] = [];
    const directBlockBoxes: LayoutBox[] = [];

    topologicalGate.children.forEach((child) => {
      if (child.kind === "block") {
        const block = blocks.get(child.name);
        if (!block) return;
        pushBlockNode(block, x, cursorY);
        const box = { x, y: cursorY, width: BLOCK_W, height: BLOCK_H, centerY: cursorY + BLOCK_H / 2 };
        childBoxes.push(box);
        directBlockBoxes.push(box);
        cursorY += BLOCK_H + Y_GAP;
        return;
      }

      if (!topology.gates[child.name]) return;
      const box = layoutGate(child.name, x, cursorY);
      childBoxes.push(box);
      cursorY += box.height + Y_GAP;
    });

    if (childBoxes.length === 0) {
      pushGateNode(gate, x, y);
      return { x, y, width: GATE_W, height: GATE_H, centerY: y + GATE_H / 2 };
    }

    const childrenBounds = boundsForBoxes(childBoxes);
    if (directBlockBoxes.length > 0) {
      pushGateFrame(topologicalGate, boundsForBoxes(directBlockBoxes));
    }

    const gateX = childrenBounds.x + childrenBounds.width + X_GAP;
    const gateY = childrenBounds.centerY - GATE_H / 2;
    pushGateNode(gate, gateX, gateY);

    const width = gateX + GATE_W - childrenBounds.x;
    const height = Math.max(childrenBounds.height, GATE_H);
    return {
      x: childrenBounds.x,
      y: Math.min(childrenBounds.y, gateY),
      width,
      height,
      centerY: childrenBounds.centerY,
    };
  }

  layoutGate(topology.root_gate.name, START_X, START_Y);

  let orphanY = START_Y;
  blocks.forEach((block) => {
    if (nodes.some((node) => node.id === `block:${block.name}`)) return;
    pushBlockNode(block, START_X, orphanY);
    orphanY += BLOCK_H + Y_GAP;
  });
  gates.forEach((gate) => {
    if (visited.has(gate.name)) return;
    pushGateNode(gate, START_X + X_GAP, orphanY);
    orphanY += GATE_H + Y_GAP;
  });

  return { nodes };

  function pushBlockNode(block: Block, x: number, y: number) {
    nodes.push({
      id: `block:${block.name}`,
      type: "block",
      position: { x, y },
      data: {
        label: block.name,
        subtitle: block.model_type,
        entityType: "block",
        raw: block,
      },
    });
  }

  function pushGateNode(gate: Gate, x: number, y: number) {
    nodes.push({
      id: `gate:${gate.name}`,
      type: "gate",
      position: { x, y },
      data: {
        label: gate.name,
        subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
        entityType: "gate",
        raw: gate,
      },
    });
  }

  function pushGateFrame(gate: TopologyGate, box: LayoutBox) {
    nodes.unshift({
      id: `frame:gate:${gate.name}`,
      type: "gateFrame",
      position: { x: box.x - FRAME_PAD_X, y: box.y - FRAME_PAD_Y },
      draggable: false,
      selectable: false,
      connectable: false,
      focusable: false,
      zIndex: -1,
      style: {
        width: box.width + FRAME_PAD_X * 2,
        height: box.height + FRAME_PAD_Y * 2,
      },
      data: {
        label: gate.name,
        subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
        entityType: "gate-frame",
        raw: gate,
      },
    });
  }
}

function topologyGateToGate(gate: TopologyGate | undefined): Gate {
  return {
    name: gate?.name || "GATE",
    type: gate?.type || "series",
    k: gate?.k || 1,
    system: "",
  };
}

function boundsForBoxes(boxes: LayoutBox[]): LayoutBox {
  const minX = Math.min(...boxes.map((box) => box.x));
  const minY = Math.min(...boxes.map((box) => box.y));
  const maxX = Math.max(...boxes.map((box) => box.x + box.width));
  const maxY = Math.max(...boxes.map((box) => box.y + box.height));
  return {
    x: minX,
    y: minY,
    width: maxX - minX,
    height: maxY - minY,
    centerY: minY + (maxY - minY) / 2,
  };
}

function topologyToEdges(topology: SystemTopology): Edge[] {
  const edges: Edge[] = [];
  Object.values(topology.gates || {}).forEach((gate) => {
    const target = `gate:${gate.name}`;
    (gate.children || []).forEach((child) => {
      if (child.kind !== "gate") return;
      const source = `${child.kind}:${child.name}`;
      edges.push({
        id: `topology:${source}->${target}`,
        source,
        target,
        type: "smoothstep",
        animated: false,
      });
    });
  });
  return edges;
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
