import type { Edge, Node } from "@xyflow/react";
import type { Block, CanvasPayload, Gate } from "../types/api";

export type RbdNodeData = {
  label: string;
  subtitle: string;
  entityType: "block" | "gate";
  raw: Block | Gate;
};

export type RbdFlowNode = Node<RbdNodeData>;

export function graphToFlow(blocks: Block[], gates: Gate[], canvas?: CanvasPayload) {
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

  const edges = ((canvas?.edges || []) as unknown as Edge[]).filter(
    (edge) => typeof edge.id === "string" && typeof edge.source === "string" && typeof edge.target === "string",
  );

  return { nodes, edges };
}

function readPosition(raw: Record<string, unknown> | undefined, fallback: { x: number; y: number }) {
  const position = raw?.position as { x?: unknown; y?: unknown } | undefined;
  return {
    x: typeof position?.x === "number" ? position.x : fallback.x,
    y: typeof position?.y === "number" ? position.y : fallback.y,
  };
}
