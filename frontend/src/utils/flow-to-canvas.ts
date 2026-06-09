import type { Edge, Node, Viewport } from "@xyflow/react";
import type { CanvasPayload } from "../types/api";
import type { RbdNodeData } from "./graph-to-flow";

export function flowToCanvas(nodes: Node<RbdNodeData>[], edges: Edge[], viewport: Viewport): CanvasPayload {
  return {
    version: 1,
    nodes: nodes
      .filter((node) => node.data.entityType !== "gate-frame")
      .map((node) => ({
        id: node.id,
        type: node.type,
        position: node.position,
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
