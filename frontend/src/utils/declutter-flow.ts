import type { RbdFlowNode } from "./graph-to-flow";

const GAP = 24;
const FRAME_PADDING = 30;

/** Move system-level blocks out of other cards and gate frames without changing connections. */
export function declutterFlow(nodes: RbdFlowNode[]): { nodes: RbdFlowNode[]; changed: boolean } {
  const arranged = nodes.map((node) => ({
    ...node,
    position: { ...node.position },
    style: node.style ? { ...node.style } : undefined,
  }));
  const byId = new Map(arranged.map((node) => [node.id, node]));
  let changed = false;

  function absolutePosition(node: RbdFlowNode): { x: number; y: number } {
    const parent = node.parentId ? byId.get(node.parentId) : undefined;
    if (!parent) return node.position;
    const origin = absolutePosition(parent);
    return { x: origin.x + node.position.x, y: origin.y + node.position.y };
  }

  function bounds(node: RbdFlowNode) {
    const position = absolutePosition(node);
    return {
      left: position.x,
      top: position.y,
      right: position.x + dimension(node.style?.width, node.type === "block" ? 147 : 240),
      bottom: position.y + dimension(node.style?.height, node.type === "block" ? 84 : 126),
    };
  }

  for (const block of arranged) {
    const parent = block.parentId ? byId.get(block.parentId) : undefined;
    if (block.type !== "block" || parent?.type !== "systemFrame") continue;
    let moved = false;

    for (let attempt = 0; attempt < arranged.length; attempt += 1) {
      const blockBounds = bounds(block);
      const obstacle = arranged.find((node) =>
        node.id !== block.id &&
        (node.type === "block" || node.type === "gateFrame") &&
        intersects(blockBounds, bounds(node)),
      );
      if (!obstacle) break;
      const obstacleBottom = bounds(obstacle).bottom;
      const shift = obstacleBottom + GAP - blockBounds.top;
      block.position.y += shift;
      changed = true;
      moved = true;
    }

    if (moved && parent) {
      const requiredHeight = block.position.y + dimension(block.style?.height, 84) + FRAME_PADDING;
      parent.style = {
        ...parent.style,
        height: Math.max(dimension(parent.style?.height, 180), requiredHeight),
      };
    }
  }

  return { nodes: arranged, changed };
}

function dimension(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function intersects(
  a: { left: number; top: number; right: number; bottom: number },
  b: { left: number; top: number; right: number; bottom: number },
): boolean {
  return a.left < b.right + GAP && a.right + GAP > b.left &&
    a.top < b.bottom + GAP && a.bottom + GAP > b.top;
}
