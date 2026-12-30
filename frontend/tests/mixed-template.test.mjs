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

const { equipmentTemplates } = await loadTypeScript("../src/data/equipment-templates.ts");
const { graphToFlow } = await loadTypeScript("../src/utils/graph-to-flow.ts");
const template = equipmentTemplates.find((item) => item.id === "mixed-figure-2-2");

function topologyFromTemplate() {
  const gates = [template.rootGate, ...template.gates];
  const children = Object.fromEntries(gates.map((gate) => [gate.name, []]));
  for (const link of template.gateLinks) {
    children[link.target].push({ kind: "gate", name: link.gate, position: link.position });
  }
  for (const block of template.blocks) {
    children[block.gate].push({ kind: "block", name: block.name, position: block.position });
  }
  return {
    root_gate: template.rootGate,
    gates: Object.fromEntries(gates.map((gate) => [gate.name, {
      ...gate,
      children: children[gate.name].sort((left, right) => left.position - right.position),
    }])),
  };
}

function reliability(topology, values, gateName = topology.root_gate.name) {
  const gate = topology.gates[gateName];
  const childValues = gate.children.map((child) => child.kind === "block"
    ? values[child.name]
    : reliability(topology, values, child.name));
  return gate.type === "series"
    ? childValues.reduce((result, value) => result * value, 1)
    : 1 - childValues.reduce((result, value) => result * (1 - value), 1);
}

test("o template reproduz os blocos, gates e posições da figura 2.2", () => {
  assert.ok(template);
  assert.deepEqual(template.blocks.map((block) => block.name).sort(), ["a", "b", "c", "d", "e", "f", "g", "h", "k"]);
  assert.equal(template.blocks.every((block) => block.ttf.length === 0), true);
  const topology = topologyFromTemplate();
  const children = (gate) => topology.gates[gate].children.map((child) => child.name);
  assert.deepEqual(children("SERIE_SISTEMA"), ["a", "PAR_RAMOS", "k"]);
  assert.deepEqual(children("PAR_RAMOS"), ["SER_RAMO_SUPERIOR", "SER_RAMO_INFERIOR"]);
  assert.deepEqual(children("SER_RAMO_SUPERIOR"), ["b", "PAR_CD_E"]);
  assert.deepEqual(children("PAR_CD_E"), ["SER_CD", "e"]);
  assert.deepEqual(children("SER_CD"), ["c", "d"]);
  assert.deepEqual(children("SER_RAMO_INFERIOR"), ["PAR_GH", "f"]);
  assert.deepEqual(children("PAR_GH"), ["g", "h"]);

  const system = "TPL_SISTEMA_MISTO";
  const blocks = template.blocks.map((block) => ({ ...block, system }));
  const gates = [template.rootGate, ...template.gates].map((gate) => ({ ...gate, k: 1, system }));
  const flow = graphToFlow(system, blocks, gates, undefined, topology);
  assert.equal(flow.nodes.length, 16);
  const byId = new Map(flow.nodes.map((node) => [node.id, node]));
  for (const block of template.blocks) {
    assert.equal(byId.get(`block:${block.name}`).data.parentGate, block.gate);
  }
  assert.equal(byId.get("gate:PAR_RAMOS").data.parentGate, "SERIE_SISTEMA");
  assert.equal(byId.get("gate:PAR_GH").data.parentGate, "SER_RAMO_INFERIOR");
  assert.ok(byId.get("block:a").position.x < byId.get("gate:PAR_RAMOS").position.x);
  assert.ok(byId.get("gate:PAR_RAMOS").position.x < byId.get("block:k").position.x);
  assert.ok(byId.get("gate:SER_RAMO_SUPERIOR").position.y < byId.get("gate:SER_RAMO_INFERIOR").position.y);
  assert.ok(byId.get("gate:PAR_GH").position.x < byId.get("block:f").position.x);
});

test("a equação da topologia produz 67,665% para as probabilidades da figura", () => {
  const result = reliability(topologyFromTemplate(), {
    a: 0.87, b: 0.75, c: 0.75, d: 0.85, e: 0.9,
    g: 0.75, h: 0.8, f: 0.65, k: 0.87,
  });
  assert.ok(Math.abs(result - 0.676650268828125) < 1e-12);
});
