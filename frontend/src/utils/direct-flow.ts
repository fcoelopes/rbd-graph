import type { Edge } from "@xyflow/react";
import type { Block, CanvasPayload, Gate } from "../types/api";
import type { RbdFlowNode } from "./graph-to-flow";

export const start = "terminal:start";
export const end = "terminal:end";

export function terminal(id: string, x: number, y: number): RbdFlowNode {
  const name = id === start ? "Início" : "Fim";
  return { id, type: "terminal", position: { x, y }, deletable: false, selectable: false,
    style: { width: 70, height: 40 },
    data: { entityType: "system", label: name, subtitle: "", raw: { name } } };
}

export function directNode(raw: Gate | Block, position: { x: number; y: number }): RbdFlowNode {
  const gate = "type" in raw;
  return {
    id: (gate ? "gate:" : "block:") + raw.name, type: gate ? "join" : "block",
    position, deletable: false, style: gate ? { width: 160, height: 84 } : { width: 196, height: 116 },
    data: { entityType: gate ? "gate" : "block", raw, label: raw.name,
      subtitle: gate ? raw.type : raw.model_type },
  };
}

export function restoreDirect(blocks: Block[], gates: Gate[], canvas: CanvasPayload) {
  const positions = new Map(canvas.nodes.map(n => [n.id, n.position as {x:number; y:number}]));
  const nodes = [terminal(start,0,112), terminal(end,840,112)];
  const visible = gates.filter(g => g.type !== "series" || positions.has("gate:"+g.name));
  [...blocks,...visible].forEach((item,i)=>nodes.push(directNode(item, {x:130+226*(i%3),y:90+150*Math.floor(i/3)})));
  for (const node of nodes) {
    const pos = positions.get(node.id);
    if (Number.isFinite(pos?.x) && Number.isFinite(pos?.y)) node.position = pos!;
  }
  const ids = new Set(nodes.map(n=>n.id));
  const edges: Edge[] = [];
  for (const e of canvas.edges) {
    const source = String(e.source), target = String(e.target);
    if (ids.has(source) && ids.has(target)) edges.push(wire(source,target));
  }
  return { nodes, edges };
}

export function wire(source: string, target: string): Edge {
  return {id: JSON.stringify([source,target]), source, target, type:"smoothstep"};
}

export function canWire(edges: Edge[], source: string, target: string) {
  if (source === end || target === start || edges.some(e=>e.source===source && e.target===target)) return false;
  const pending = [target], visited = new Set<string>();
  while (pending.length) {
    const id = pending.pop()!;
    if (id === source) return false;
    if (visited.has(id)) continue;
    visited.add(id);
    for (const e of edges) if (e.source === id) pending.push(e.target);
  }
  return true;
}

export function freeSlot(nodes: RbdFlowNode[]) {
  for (let i=0; ; i++) {
    const x = 130 + 226 * (i%3), y = 90 + 150 * Math.floor(i/3);
    if (!nodes.some(n=>x < n.position.x+Number(n.style?.width ?? 196)+16 &&
        x+212>n.position.x && y<n.position.y+132 && y+132>n.position.y)) return {x,y};
  }
}

// Compute columns from wiring only. Preserve the current vertical order of siblings.
export function organize(nodes:RbdFlowNode[], edges:Edge[]) {
  const levels = new Map<string,number>();
  const pending = new Set(nodes.map(n=>n.id));
  while (pending.size) {
    const previous = pending.size;
    for (const id of pending) {
      const inputs = edges.filter(e=>e.target===id).map(e=>e.source);
      if (inputs.some(key=>!levels.has(key))) continue;
      levels.set(id, Math.max(id===start?0:1,...inputs.map(key=>levels.get(key)!+1)));
      pending.delete(id);
    }
    if (previous===pending.size) return nodes;
  }
  levels.set(end,1+Math.max(...nodes.filter(n=>n.id!==end).map(n=>levels.get(n.id)!)));
  return nodes.map(n=>{
    const column=levels.get(n.id)!;
    const peers=nodes.filter(item=>levels.get(item.id)===column).sort((a,b)=>a.position.y-b.position.y);
    const y=160+(peers.indexOf(n)-(peers.length-1)/2)*156-Number(n.style?.height??84)/2;
    return {...n,position:{x:column*248,y}};
  });
}
