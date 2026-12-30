import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/utils/declutter-flow.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { declutterFlow } = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

function node(id, type, position, parentId, style) {
  return { id, type, position, parentId, style, data: { label: id, entityType: type } };
}

test("bloco externo sobreposto sai da moldura sem alterar os outros nós", () => {
  const sourceNodes = [
    node("system:S", "systemFrame", { x: 10, y: 10 }, undefined, { width: 380, height: 250 }),
    node("gate:G", "gateFrame", { x: 40, y: 50 }, "system:S", { width: 250, height: 180 }),
    node("block:A", "block", { x: 50, y: 70 }, "gate:G", { width: 147, height: 84 }),
    node("block:B", "block", { x: 135, y: 145 }, "system:S", { width: 147, height: 84 }),
  ];
  const result = declutterFlow(sourceNodes);
  const byId = new Map(result.nodes.map((item) => [item.id, item]));
  const outside = byId.get("block:B");
  assert.equal(result.changed, true);
  assert.equal(outside.position.x, 135);
  assert.ok(10 + outside.position.y >= 10 + 50 + 180 + 24);
  assert.deepEqual(byId.get("block:A").position, { x: 50, y: 70 });
  assert.ok(byId.get("system:S").style.height >= outside.position.y + 84 + 30);
  assert.deepEqual(sourceNodes[3].position, { x: 135, y: 145 });
});

test("layout sem colisão mantém posições e viewport salvo", () => {
  const nodes = [
    node("system:S", "systemFrame", { x: 0, y: 0 }, undefined, { width: 700, height: 400 }),
    node("gate:G", "gateFrame", { x: 30, y: 50 }, "system:S", { width: 230, height: 180 }),
    node("block:A", "block", { x: 40, y: 80 }, "gate:G", { width: 147, height: 84 }),
    node("block:B", "block", { x: 400, y: 100 }, "system:S", { width: 147, height: 84 }),
  ];
  const result = declutterFlow(nodes);
  assert.equal(result.changed, false);
  assert.deepEqual(result.nodes.map((item) => item.position), nodes.map((item) => item.position));
});
