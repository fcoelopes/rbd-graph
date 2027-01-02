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
const demo = equipmentTemplates.find(t => t.id === "gear-drive-crow");
test("motoredutor em série com quatro rolamentos, duas engrenagens e motor Crow", () => {
  assert.equal(demo.rootGate.type,"series");
  assert.deepEqual(demo.blocks.map(b=>b.position),[0,1,2,3,4,5,6]);
  assert.ok(demo.blocks.every(b=>b.gate===demo.rootGate.name));
  assert.equal(demo.blocks.filter(b=>b.name.startsWith("R")).length,4);
  assert.deepEqual(demo.blocks.filter(b=>b.model_type==="failure_modes").map(b=>b.modes.length),[2,2]);
  const motor = demo.blocks[0];
  assert.equal(motor.model_type,"repairable_crow");
  assert.deepEqual(motor.repair_times,[]);
  assert.equal(motor.ttf.length,22);
  let total = 0;
  const times = motor.ttf.map(dt=>total+=dt);
  assert.ok(Math.abs(total-620)<1e-8);
  assert.ok(Math.abs(22/times.reduce((s,t)=>s+Math.log(total/t),0)-.6142104)<1e-7);
});
