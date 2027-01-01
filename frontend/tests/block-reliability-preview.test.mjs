import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/utils/block-reliability-preview.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { blockReliabilityPreview } = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

test("prévia usa a curva calculada do ativo correto, inclusive Crow reparável", () => {
  const result = {
    t: 240,
    blocks_nr: [{ name: "a", R_t: 0.8, life_curve: [[0, 1, 0.01], [240, 0.8, 0.02]] }],
    blocks_r: [{ name: "b", R_t: 0.6, life_curve: [[0, 1, null], [240, 0.6, 0.02]] }],
  };
  assert.deepEqual(blockReliabilityPreview(result, "a"), {
    points: [{ time: 0, reliability: 1 }, { time: 240, reliability: 0.8 }],
    missionTime: 240, missionReliability: 0.8, repairable: false,
  });
  assert.equal(blockReliabilityPreview(result, "b")?.repairable, true);
  assert.equal(blockReliabilityPreview(result, "c"), null);
});

test("prévia não desenha curva insuficiente ou pontos inválidos", () => {
  assert.equal(blockReliabilityPreview({ blocks_nr: [{ name: "a", life_curve: [[0, 1], [1, NaN]] }] }, "a"), null);
  assert.deepEqual(blockReliabilityPreview({ blocks_nr: [{ name: "a", life_curve: [[0, 1], [1, 2], [2, 0.5]] }] }, "a")?.points,
    [{ time: 0, reliability: 1 }, { time: 2, reliability: 0.5 }]);
});
