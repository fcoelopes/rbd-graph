import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/utils/rbd-command.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { parseRbdCommand } = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

test("creates series and parallel stages with explicit order", () => {
  assert.deepEqual(parseRbdCommand("gate add SERIE_01 series"), {
    kind: "gate", name: "SERIE_01", gateType: "series", k: 1, after: undefined,
  });
  assert.deepEqual(parseRbdCommand("gate add PAR_01 parallel after=SERIE_01"), {
    kind: "gate", name: "PAR_01", gateType: "parallel", k: 1, after: "SERIE_01",
  });
});

test("expands observation quantities for blocks and modes", () => {
  const block = parseRbdCommand("block add BLK_01 gate=SERIE_01 ttf=400x2,850 suspended=1000x3");
  assert.deepEqual(block.ttf, [400, 400, 850]);
  assert.deepEqual(block.suspended, [1000, 1000, 1000]);
  const mode = parseRbdCommand('mode add BLK_02 "Falha elétrica" ttf=400x2 suspended=1000x3');
  assert.equal(mode.name, "Falha elétrica");
  assert.deepEqual(mode.ttf, [400, 400]);
  assert.deepEqual(mode.suspended, [1000, 1000, 1000]);
});

test("rejects incomplete or invalid observations before API writes", () => {
  assert.throws(() => parseRbdCommand('mode add BLK_02 "Falha elétrica ttf=400'), /Aspas não fechadas/);
  assert.throws(() => parseRbdCommand("block add BLK_01 ttf=400x0,850"), /quantidade inválida/);
  assert.throws(() => parseRbdCommand("block add BLK_01 ttf=400x10001"), /quantidade inválida/);
  assert.throws(() => parseRbdCommand("block add BLK_01 ttf=400,850 modelo=abc"), /Opção desconhecida/);
  assert.throws(() => parseRbdCommand("block add BLK_01 model=repairable_crow ttf=400,850"), /tempos de reparo/);
});

test("accepts the same rbd system create syntax used in SYS.txt", () => {
  assert.deepEqual(parseRbdCommand('rbd system create "SYS_TESTE"'), { kind: "system-create", name: "SYS_TESTE" });
  assert.deepEqual(parseRbdCommand("rbd system list"), { kind: "system-list" });
  assert.deepEqual(parseRbdCommand("rbd system connect BOMBA -s PLANTA --gate G_ROOT"), {
    kind: "system-connect", child: "BOMBA", system: "PLANTA", gate: "G_ROOT",
  });
});

test("parses gate creation and explicit CLI connections without auto wiring", () => {
  assert.deepEqual(parseRbdCommand('rbd gate add "G_SERIE" -s "SYS_TESTE" --type series'), {
    kind: "gate", name: "G_SERIE", system: "SYS_TESTE", gateType: "series", k: 1, cliSyntax: true,
  });
  assert.deepEqual(parseRbdCommand('rbd gate connect G_SERIE -s SYS_TESTE --to SYS_TESTE --target-type system'), {
    kind: "gate-connect", source: "G_SERIE", system: "SYS_TESTE", target: "SYS_TESTE", targetType: "system",
  });
  assert.deepEqual(parseRbdCommand("rbd gate connect G_BOMBAS -s SYS_TESTE --to G_ROOT --target-type gate"), {
    kind: "gate-connect", source: "G_BOMBAS", system: "SYS_TESTE", target: "G_ROOT", targetType: "gate",
  });
});

test("parses CLI block data, modes, connections, and analysis options", () => {
  const block = parseRbdCommand('rbd block add "Motor" -s "SYS_TESTE" --ttf 400x2,800 --repair-times 12,8');
  assert.equal(block.kind, "block");
  assert.equal(block.model, "replaceable");
  assert.deepEqual(block.ttf, [400, 400, 800]);
  assert.deepEqual(block.repairTimes, [12, 8]);
  assert.deepEqual(parseRbdCommand('rbd block connect "Motor" -s SYS_TESTE --gate G_ROOT'), {
    kind: "connect", source: "Motor", target: "G_ROOT", system: "SYS_TESTE",
  });
  const mode = parseRbdCommand('rbd block mode-add "Motor" -s SYS_TESTE --name "Quebra" --ttf 980,1253');
  assert.equal(mode.kind, "mode");
  assert.equal(mode.name, "Quebra");
  assert.deepEqual(mode.ttf, [980, 1253]);
  assert.deepEqual(parseRbdCommand("rbd calc SYS_TESTE --t 2000 --bx 10"), {
    kind: "calc", system: "SYS_TESTE", time: 2000, bx: 10,
  });
  assert.deepEqual(parseRbdCommand("rbd summary SYS_TESTE --t 2000"), {
    kind: "summary", system: "SYS_TESTE", time: 2000,
  });
});

test("rejects malformed CLI options instead of silently changing the topology", () => {
  assert.throws(() => parseRbdCommand("rbd gate add G_ROOT -s SYS_TESTE"), /Uso:/);
  assert.throws(() => parseRbdCommand("rbd gate add G_ROOT -s SYS_TESTE --type xyz"), /--type/);
  assert.throws(() => parseRbdCommand("rbd gate add G_ROOT -s --type series"), /valor para -s/);
  assert.throws(() => parseRbdCommand("rbd block add Motor -s SYS_TESTE --ttf 400 --ttf 800"), /repetida/);
  assert.throws(() => parseRbdCommand("rbd system delete SYS_TESTE"), /não disponível/);
});

test("usa o RBD aberto quando -s é omitido no terminal do editor", () => {
  const gate = parseRbdCommand("rbd gate add G_ROOT --type series", "RBD");
  assert.equal(gate.system, "RBD");
  const block = parseRbdCommand("rbd block add Bomba --ttf 400,800", "RBD");
  assert.equal(block.system, "RBD");
  assert.deepEqual(parseRbdCommand("rbd block connect Bomba --gate G_ROOT", "RBD"), {
    kind: "connect", source: "Bomba", target: "G_ROOT", system: "RBD",
  });
  assert.deepEqual(parseRbdCommand("rbd gate root G_ROOT", "RBD"), {
    kind: "gate-root", gate: "G_ROOT", system: "RBD",
  });
  assert.equal(parseRbdCommand("rbd calc --t 1000", "RBD").system, "RBD");
  assert.equal(parseRbdCommand("rbd system topology", "RBD").system, "RBD");
});

test("-s explícito mantém prioridade e sistema implícito não existe fora do editor", () => {
  assert.equal(parseRbdCommand("rbd gate add G_ROOT -s OUTRO --type series", "RBD").system, "OUTRO");
  assert.throws(() => parseRbdCommand("rbd gate add G_ROOT --type series"), /Uso:/);
});

test("CLI embutida acrescenta TTFs de um bloco existente no sistema aberto", () => {
  assert.deepEqual(parseRbdCommand('rbd block append-ttf "BLK_01" -s "BOMBEAMENTO" --ttf 400,850,1000', "BOMBEAMENTO"), {
    kind: "block-append-ttf", system: "BOMBEAMENTO", block: "BLK_01", ttf: [400, 850, 1000],
  });
  assert.deepEqual(parseRbdCommand('rbd block append-ttf "BLK_01" -t 400x3', "BOMBEAMENTO"), {
    kind: "block-append-ttf", system: "BOMBEAMENTO", block: "BLK_01", ttf: [400, 400, 400],
  });
  assert.throws(() => parseRbdCommand('rbd block append-ttf BLK_01 --ttf 400x0', "BOMBEAMENTO"), /quantidade inválida/);
  assert.throws(() => parseRbdCommand('rbd block append-ttf BLK_01 --ttf 400 --unknown 2', "BOMBEAMENTO"), /Opção desconhecida/);
});

test("CLI embutida substitui os TTFs antigos por lista válida", () => {
  assert.deepEqual(parseRbdCommand('rbd block update BLK_01 --ttf 400,850', "BOMBEAMENTO"), {
    kind: "block-update-observations", system: "BOMBEAMENTO", block: "BLK_01", ttf: [400, 850], suspended: undefined,
  });
  assert.deepEqual(parseRbdCommand('rbd block update BLK_01 --tbf 400,850', "BOMBEAMENTO").ttf, [400, 850]);
  assert.throws(() => parseRbdCommand('rbd block update BLK_01 --ttf 400', "BOMBEAMENTO"), /ao menos dois/);
});

test("nome do sistema aberto é canônico mesmo com maiúsculas diferentes", () => {
  const command = parseRbdCommand('rbd block append-ttf "BLK_01" -s "BOMBEAMENTO" --ttf 400,850,1000', "Bombeamento");
  assert.equal(command.system, "Bombeamento");
  assert.equal(parseRbdCommand("rbd block list -s BOMBEAMENTO", "Bombeamento").system, "Bombeamento");
  assert.equal(parseRbdCommand("rbd summary BOMBEAMENTO --t 2000", "Bombeamento").system, "Bombeamento");
  assert.equal(parseRbdCommand("rbd block append-ttf BLK_01 -s OUTRO --ttf 400", "Bombeamento").system, "OUTRO");
});


test("CLI do frontend acrescenta e substitui suspensões sem exigir TTF no mesmo comando", () => {
  assert.deepEqual(parseRbdCommand('rbd block append-suspended BLK_01 --suspended 1000x3', "Bombeamento"), {
    kind: "block-append-suspended", system: "Bombeamento", block: "BLK_01", suspended: [1000, 1000, 1000],
  });
  assert.deepEqual(parseRbdCommand('rbd block update BLK_01 --suspended 800,1200', "Bombeamento"), {
    kind: "block-update-observations", system: "Bombeamento", block: "BLK_01", ttf: undefined, suspended: [800, 1200],
  });
  assert.deepEqual(parseRbdCommand('rbd block update BLK_01 --ttf 400,850 --suspended 1000x2', "Bombeamento"), {
    kind: "block-update-observations", system: "Bombeamento", block: "BLK_01", ttf: [400, 850], suspended: [1000, 1000],
  });
  assert.throws(() => parseRbdCommand('rbd block append-suspended BLK_01 --suspended 0', "Bombeamento"), /quantidade inválida/);
  assert.throws(() => parseRbdCommand('rbd block update BLK_01', "Bombeamento"), /Uso:/);
});
