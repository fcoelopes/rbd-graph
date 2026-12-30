import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/utils/graph-to-flow.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { graphToFlow } = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

function fixture(savedBlock) {
  const system = "S";
  const blocks = [{ name: "B", model_type: "non_repairable", system }];
  const gates = [{ name: "G", type: "series", k: 1, system }];
  const topology = {
    root_gate: { name: "G", type: "series", k: 1 },
    gates: { G: { name: "G", type: "series", k: 1, children: [{ kind: "block", name: "B" }] } },
  };
  const canvas = {
    version: 3,
    nodes: [
      { id: "system:S", position: { x: 20, y: 20 }, style: { width: 900, height: 500 } },
      { id: "gate:G", parentId: "system:S", position: { x: 120, y: 100 } },
      savedBlock,
    ],
    edges: [], viewport: null,
  };
  return graphToFlow(system, blocks, gates, canvas, topology);
}

test("bloco legado é relayoutado sem parentId e recebe linha até o gate", () => {
  const { nodes, edges } = fixture({ id: "block:B", parentId: "system:S", position: { x: 520, y: 180 } });
  const block = nodes.find((node) => node.id === "block:B");
  assert.equal(block.parentId, undefined);
  assert.equal(block.data.parentGate, "G");
  assert.ok(edges.some((edge) => edge.source === "block:B" && edge.target === "gate:G"));
});

test("bloco legado aninhado no gate usa apenas a hierarquia lógica", () => {
  const { nodes, edges } = fixture({ id: "block:B", parentId: "gate:G", position: { x: 55, y: 80 } });
  assert.equal(nodes.find((node) => node.id === "block:B").data.parentGate, "G");
  assert.ok(edges.some((edge) => edge.source === "block:B" && edge.target === "gate:G"));
});

test("mover a ligação de um gate para outro atualiza o pai lógico do bloco", () => {
  const system = "S";
  const blocks = [{ name: "B", model_type: "non_repairable", system }];
  const gates = ["OLD", "NEW"].map((name) => ({ name, type: "series", k: 1, system }));
  const topology = {
    root_gate: { name: "NEW", type: "series", k: 1 },
    gates: {
      NEW: { name: "NEW", type: "series", k: 1, children: [{ kind: "block", name: "B" }] },
      OLD: { name: "OLD", type: "series", k: 1, children: [] },
    },
  };
  const canvas = {
    version: 3, edges: [], viewport: null,
    nodes: [
      { id: "system:S", position: { x: 20, y: 20 }, style: { width: 900, height: 500 } },
      { id: "gate:OLD", parentId: "system:S", position: { x: 100, y: 100 } },
      { id: "gate:NEW", parentId: "system:S", position: { x: 500, y: 100 } },
      { id: "block:B", parentId: "gate:OLD", position: { x: 60, y: 80 } },
    ],
  };
  const { nodes, edges } = graphToFlow(system, blocks, gates, canvas, topology);
  const block = nodes.find((node) => node.id === "block:B");
  assert.equal(block.parentId, undefined);
  assert.equal(block.data.parentGate, "NEW");
  assert.ok(edges.some((edge) => edge.source === "block:B" && edge.target === "gate:NEW"));
  assert.equal(edges.some((edge) => edge.source === "block:B" && edge.target === "gate:OLD"), false);
});
