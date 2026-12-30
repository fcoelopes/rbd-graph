import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

async function loadTypeScript(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const javascript = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));
}

const { graphToGroupedFlow } = await loadTypeScript("../src/utils/graph-to-grouped-flow.ts");
const { flowToCanvas } = await loadTypeScript("../src/utils/flow-to-canvas.ts");

const system = "SYS_TESTE";
const blocks = ["BLK_01", "BLK_02"].map((name) => ({ name, system, model_type: "non_repairable" }));
const gates = [{ name: "SERIE_01", system, type: "series", k: 1 }];
const topology = {
  root_gate: { name: "SERIE_01", type: "series", k: 1 },
  gates: {
    SERIE_01: {
      name: "SERIE_01", type: "series", k: 1,
      children: blocks.map((block) => ({ kind: "block", name: block.name })),
    },
  },
};

test("o editor agrupa blocos no gate e restaura as posições ao reabrir", () => {
  const first = graphToGroupedFlow(system, blocks, gates, undefined, topology);
  const byId = new Map(first.nodes.map((node) => [node.id, node]));
  assert.equal(byId.get("gate:SERIE_01").type, "gateFrame");
  assert.equal(byId.get("gate:SERIE_01").parentId, `system:${system}`);
  assert.equal(byId.get("block:BLK_01").parentId, "gate:SERIE_01");
  assert.equal(byId.get("block:BLK_02").parentId, "gate:SERIE_01");
  assert.equal(byId.get("block:BLK_01").data.parentGate, "SERIE_01");

  const saved = flowToCanvas(first.nodes, first.edges, { x: 16, y: 28, zoom: 0.9 });
  const reopened = graphToGroupedFlow(system, blocks, gates, saved, topology);
  for (const node of first.nodes) {
    const restored = reopened.nodes.find((item) => item.id === node.id);
    assert.deepEqual(restored?.position, node.position, node.id);
    assert.equal(restored?.parentId, node.parentId, node.id);
  }
});

test("coordenadas do canvas plano antigo não deslocam blocos para fora do gate", () => {
  const legacy = {
    version: 3,
    nodes: [
      { id: "gate:SERIE_01", type: "gate", position: { x: 1200, y: 800 } },
      { id: "block:BLK_01", type: "block", position: { x: 1600, y: 900 } },
    ],
    edges: [],
    viewport: { x: -1000, y: -700, zoom: 0.3 },
  };
  const reopened = graphToGroupedFlow(system, blocks, gates, legacy, topology);
  const gate = reopened.nodes.find((node) => node.id === "gate:SERIE_01");
  const block = reopened.nodes.find((node) => node.id === "block:BLK_01");
  assert.equal(gate.type, "gateFrame");
  assert.equal(block.parentId, gate.id);
  assert.ok(block.position.x < Number(gate.style.width));
  assert.ok(block.position.y < Number(gate.style.height));
});

test("agrupador série automático mostra apenas as etapas reais lado a lado", () => {
  const automatic = {
    root_gate: { name: "SERIE_ETAPAS", type: "series", k: 1 },
    gates: {
      SERIE_ETAPAS: { name: "SERIE_ETAPAS", type: "series", k: 1, auto_series: true,
        children: [{ kind: "gate", name: "SERIE_01" }, { kind: "gate", name: "SERIE_02" }] },
      SERIE_01: { name: "SERIE_01", type: "series", k: 1, children: [] },
      SERIE_02: { name: "SERIE_02", type: "series", k: 1, children: [] },
    },
  };
  const stages = ["SERIE_ETAPAS", "SERIE_01", "SERIE_02"].map((name) => ({ name, system, type: "series", k: 1 }));
  const { nodes, edges } = graphToGroupedFlow(system, [], stages, undefined, automatic);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  assert.equal(byId.has("gate:SERIE_ETAPAS"), false);
  assert.ok(byId.get("gate:SERIE_01").position.x < byId.get("gate:SERIE_02").position.x);
  assert.ok(edges.some((edge) => edge.source === "gate:SERIE_01" && edge.target === "gate:SERIE_02"));
});
