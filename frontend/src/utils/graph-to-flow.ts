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
    (edge) => typeof edge.id === "string" && typeof edge.source === "string" && typeof edge.target === "string",
  );
  const topologyEdges = topology ? topologyToEdges(topology) : [];
  const edges = mergeEdges(topologyEdges, savedEdges);

  return { nodes, edges };
}

function topologyToEdges(topology: SystemTopology): Edge[] {
  const edges: Edge[] = [];
  Object.values(topology.gates || {}).forEach((gate) => {
    const target = `gate:${gate.name}`;
    (gate.children || []).forEach((child) => {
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
