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

  if (topology) {
    nodes.unshift(...topologyToFrames(topology, nodes));
  }

  const savedEdges = ((canvas?.edges || []) as unknown as Edge[]).filter(
    (edge) =>
      typeof edge.id === "string" &&
      typeof edge.source === "string" &&
      typeof edge.target === "string" &&
      isGateToGateEdge(edge),
  );
  const topologyEdges = topology ? topologyToEdges(topology) : [];
  const edges = mergeEdges(topologyEdges, savedEdges);

  return { nodes, edges };
}

function topologyToFrames(topology: SystemTopology, nodes: RbdFlowNode[]): RbdFlowNode[] {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const frames: RbdFlowNode[] = [];

  Object.values(topology.gates || {}).forEach((gate) => {
    const childNodes = (gate.children || [])
      .map((child) => byId.get(`${child.kind}:${child.name}`))
      .filter((node): node is RbdFlowNode => Boolean(node));

    if (childNodes.length === 0) return;

    const box = boundsFor(childNodes);
    const paddingX = 58;
    const paddingY = 42;
    frames.push({
      id: `frame:gate:${gate.name}`,
      type: "gateFrame",
      position: { x: box.x - paddingX, y: box.y - paddingY },
      draggable: false,
      selectable: false,
      connectable: false,
      focusable: false,
      zIndex: -1,
      style: {
        width: box.width + paddingX * 2,
        height: box.height + paddingY * 2,
      },
      data: {
        label: gate.name,
        subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
        entityType: "gate-frame",
        raw: gate,
      },
    });
  });

  return frames;
}

function boundsFor(nodes: RbdFlowNode[]) {
  const nodeWidth = 180;
  const nodeHeight = 92;
  const minX = Math.min(...nodes.map((node) => node.position.x));
  const minY = Math.min(...nodes.map((node) => node.position.y));
  const maxX = Math.max(...nodes.map((node) => node.position.x + nodeWidth));
  const maxY = Math.max(...nodes.map((node) => node.position.y + nodeHeight));
  return {
    x: minX,
    y: minY,
    width: maxX - minX,
    height: maxY - minY,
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

function mergeEdges(topologyEdges: Edge[], savedEdges: Edge[]) {
  const byPair = new Map<string, Edge>();
  topologyEdges.forEach((edge) => {
    byPair.set(edgeKey(edge), edge);
  });
  savedEdges.forEach((edge) => {
    byPair.set(edgeKey(edge), {
      ...edge,
      type: edge.type || "smoothstep",
    });
  });
  return Array.from(byPair.values());
}

function edgeKey(edge: Edge) {
  return `${edge.source}:${edge.sourceHandle || ""}->${edge.target}:${edge.targetHandle || ""}`;
}

function readPosition(raw: Record<string, unknown> | undefined, fallback: { x: number; y: number }) {
  const position = raw?.position as { x?: unknown; y?: unknown } | undefined;
  return {
    x: typeof position?.x === "number" ? position.x : fallback.x,
    y: typeof position?.y === "number" ? position.y : fallback.y,
  };
}
