import type { Edge, Node, Viewport } from "@xyflow/react";
import type { CanvasPayload } from "../types/api";
import type { RbdNodeData } from "./graph-to-flow";

export function flowToCanvas(nodes: Node<RbdNodeData>[], edges: Edge[], viewport: Viewport, interpretation: "canvas" | "graph" = "canvas"): CanvasPayload {
  const nodeById = new Map(nodes.map((node) => [node.id, node]));

  return {
    version: nodes.some(n => n.type === "terminal") ? 4 : 3,
    interpretation,
    nodes: nodes.map((node) => ({
        id: node.id,
        type: node.type,
        parentId: node.parentId,
        position: canvasPosition(node, nodeById),
        style: {
          width: node.measured?.width ?? node.style?.width,
          height: node.measured?.height ?? node.style?.height,
        },
        data: {
          label: node.data.label,
          entityType: node.data.entityType,
        },
      })),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: edge.sourceHandle,
      targetHandle: edge.targetHandle,
    })),
    viewport,
  };
}

function canvasPosition(node: Node<RbdNodeData>, nodeById: Map<string, Node<RbdNodeData>>) {
  const parent = node.parentId ? nodeById.get(node.parentId) : undefined;
  if (parent?.data.entityType === "system") {
    return {
      x: parent.position.x + node.position.x,
      y: parent.position.y + node.position.y,
    };
  }
  return node.position;
}
