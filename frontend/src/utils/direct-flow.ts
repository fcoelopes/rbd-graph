import type { EquipmentTemplate } from "../data/equipment-templates";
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

export function junctionNode(position: { x: number; y: number }, id = `junction:${crypto.randomUUID()}`): RbdFlowNode {
  return { id, type: "junction", position, deletable: false,
    style: { width: 12, height: 12 },
    data: { entityType: "junction", label: "Junção", subtitle: "", raw: { name: "Junção" } } };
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
  const savedNodes = new Map(canvas.nodes.map(n => [n.id, n]));
  const positions = new Map(canvas.nodes.map(n => [n.id, n.position as {x:number; y:number}]));
  const nodes = [terminal(start,0,112), terminal(end,840,112)];
  const visible = gates.filter(g => g.type !== "series" || positions.has("gate:"+g.name));
  [...blocks,...visible].forEach((item,i)=>nodes.push(directNode(item, {x:130+226*(i%3),y:90+150*Math.floor(i/3)})));
  for (const item of canvas.nodes) {
    if (item.type !== "junction" || typeof item.id !== "string" || !item.id.startsWith("junction:")) continue;
    nodes.push(junctionNode({x:450,y:112}, item.id));
  }
  for (const node of nodes) {
    const pos = positions.get(node.id);
    if (pos && Number.isFinite(pos.x) && Number.isFinite(pos.y)) {
      const savedStyle = savedNodes.get(node.id)?.style as { width?: number; height?: number } | undefined;
      const oldWidth = Number(savedStyle?.width ?? 12), oldHeight = Number(savedStyle?.height ?? 12);
      node.position = node.type === "junction" && oldWidth > 12 && oldHeight > 12
        ? { x: pos.x + (oldWidth - 12) / 2, y: pos.y + (oldHeight - 12) / 2 }
        : pos;
    }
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

export function simplifyParallelLayer(nodes: RbdFlowNode[], edges: Edge[], id = `junction:${crypto.randomUUID()}`) {
  const byId = new Map(nodes.map(node => [node.id, node]));
  const outgoing = new Map<string, Set<string>>();
  const incoming = new Map<string, Set<string>>();
  for (const edge of edges) {
    if (!byId.has(edge.source) || !byId.has(edge.target)) continue;
    if (!outgoing.has(edge.source)) outgoing.set(edge.source, new Set());
    if (!incoming.has(edge.target)) incoming.set(edge.target, new Set());
    outgoing.get(edge.source)!.add(edge.target);
    incoming.get(edge.target)!.add(edge.source);
  }
  const groups = new Map<string, string[]>();
  for (const [source, targets] of outgoing) {
    if (targets.size < 2 || !["block", "join"].includes(byId.get(source)?.type ?? "")) continue;
    const key = [...targets].sort().join("\0");
    groups.set(key, [...(groups.get(key) ?? []), source]);
  }
  for (const [key, sources] of groups) {
    if (sources.length < 2) continue;
    const targets = key.split("\0");
    if (targets.some(target => incoming.get(target)?.size !== sources.length ||
        sources.some(source => !incoming.get(target)?.has(source)))) continue;
    const sourceRight = Math.max(...sources.map(source => {
      const node = byId.get(source)!;
      return node.position.x + Number(node.style?.width ?? 196);
    }));
    const targetLeft = Math.min(...targets.map(target => byId.get(target)!.position.x));
    const centerY = targets.reduce((sum, target) => {
      const node = byId.get(target)!;
      return sum + node.position.y + Number(node.style?.height ?? 116) / 2;
    }, 0) / targets.length;
    const point = junctionNode({x: (sourceRight + targetLeft) / 2 - 6, y: centerY - 6}, id);
    const sourceSet = new Set(sources), targetSet = new Set(targets);
    const nextEdges = edges.filter(edge => !(sourceSet.has(edge.source) && targetSet.has(edge.target)));
    nextEdges.push(...sources.map(source => wire(source, id)), ...targets.map(target => wire(id, target)));
    return { nodes: [...nodes, point], edges: nextEdges };
  }
  return null;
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

// Templates describe a tree. Only the physical blocks and voting gates need
// database identities in v4. A parallel fork shares its inlet and ends at a junction.
export function templateFlow(template: EquipmentTemplate, blocks: Block[], votes: Gate[]) {
  const groups = new Map([template.rootGate, ...template.gates].map(g=>[g.name,g]));
  const assets = new Map(blocks.map(b=>[b.name,b]));
  const voting = new Map(votes.map(g=>[g.name,g]));
  const visited = new Set<string>();
  const nodes = [terminal(start,0,112)];
  const edges: Edge[] = [];
  let branchOrder = 0;

  function append(node:RbdFlowNode, inputs:string[]) {
    node.position.y = branchOrder++;
    nodes.push(node);
    for (const input of inputs) edges.push(wire(input,node.id));
    return node.id;
  }

  function visit(name:string, inlet:string):string {
    const gate = groups.get(name);
    if (!gate || visited.has(name)) throw new Error("Grupo inválido ou repetido: "+name);
    visited.add(name);
    const children = [
      ...template.gateLinks.filter(link=>link.target===name).map(link=>({
        position:link.position, connect:(source:string)=>visit(link.gate,source)
      })),
      ...template.blocks.filter(b=>b.gate===name).map(b=>({
        position:b.position, connect:(source:string)=>{
          const asset = assets.get(b.name);
          if (!asset || nodes.some(n=>n.id==="block:"+b.name)) throw new Error("Bloco inválido: "+b.name);
          return append(directNode(asset,{x:0,y:0}),[source]);
        }
      }))
    ].sort((a,b)=>(a.position??Infinity)-(b.position??Infinity));
    if (!children.length) throw new Error("Grupo vazio: "+name);
    if (gate.type==="series") return children.reduce((src,c)=>c.connect(src),inlet);
    const outlets = children.map(c=>c.connect(inlet));
    if (gate.type==="parallel") return append(junctionNode({x:0,y:0},"junction:"+name),outlets);
    const vote = voting.get(name);
    if (!vote || !Number.isInteger(vote.k) || vote.k<1 || vote.k>outlets.length || vote.k!==(gate.k??1))
      throw new Error("Votação inválida: "+name);
    return append(directNode(vote,{x:0,y:0}),outlets);
  }

  const outlet = visit(template.rootGate.name,start);
  if (visited.size!==groups.size || nodes.filter(n=>n.type==="block").length!==template.blocks.length)
    throw new Error("O modelo contém componentes desconectados.");
  append(terminal(end,0,112),[outlet]);
  return {nodes:organize(nodes,edges),edges};
}
