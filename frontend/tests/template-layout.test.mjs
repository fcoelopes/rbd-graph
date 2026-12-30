import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/utils/graph-to-flow.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { graphToFlow, nextSeriesInsertionSource } = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

function templateFlow(subsystems, rootType = "series", view = "edit") {
  const system = "TPL_TESTE";
  const root = "SISTEMA";
  const gates = [root, ...subsystems.map((entry) => entry.name)].map((name) => ({
    name, type: name === root ? rootType : "series", k: 1, system,
  }));
  const blocks = subsystems.flatMap((entry) => entry.blocks.map((name) => ({
    name, model_type: "non_repairable", ttf: [1000, 1200], system,
  })));
  const topology = {
    root_gate: { name: root, type: rootType, k: 1 },
    gates: {
      [root]: { name: root, type: rootType, k: 1, children: subsystems.map((entry) => ({ kind: "gate", name: entry.name })) },
      ...Object.fromEntries(subsystems.map((entry) => [entry.name, {
        name: entry.name, type: "series", k: 1,
        children: entry.blocks.map((name) => ({ kind: "block", name })),
      }])),
    },
  };
  return graphToFlow(system, blocks, gates, { version: 1, nodes: [], edges: [], viewport: null }, topology, view);
}

function assertTemplateHierarchy(subsystems) {
  const { nodes, edges } = templateFlow(subsystems);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const root = byId.get("gate:SISTEMA");
  assert.equal(root.parentId, undefined);
  assert.equal(nodes.some((node) => node.type === "systemFrame" || node.type === "gateFrame"), false);
  for (const subsystem of subsystems) {
    const gate = byId.get(`gate:${subsystem.name}`);
    assert.equal(gate.data.parentGate, "SISTEMA");
    for (const block of subsystem.blocks) {
      assert.equal(byId.get(`block:${block}`).data.parentGate, subsystem.name);
    }
  }
  assert.equal(nodes.length, 1 + subsystems.length + subsystems.reduce((count, entry) => count + entry.blocks.length, 0));
  assert.ok(edges.some((edge) => edge.target === root.id));
}

test("o template moto-bomba mantém os quatro subsistemas dentro do gate série", () => {
  assertTemplateHierarchy([
    { name: "ACIONAMENTO", blocks: ["MOTOR_ELETRICO", "PAINEL_PARTIDA_INVERSOR"] },
    { name: "TRANSMISSAO", blocks: ["ACOPLAMENTO_ELASTICO", "ALINHAMENTO_BASE"] },
    { name: "BOMBA_CENTRIFUGA", blocks: ["CARCACA_VOLUTA", "ROTOR_IMPULSOR", "MANCAIS_BOMBA"] },
    { name: "VEDACAO_LUBRIFICACAO", blocks: ["SELO_MECANICO", "SISTEMA_LUBRIFICACAO"] },
  ]);
});

test("o template compressor mantém os cinco subsistemas dentro do gate série", () => {
  assertTemplateHierarchy([
    { name: "ACIONAMENTO_COMPRESSOR", blocks: ["MOTOR_PRINCIPAL", "ACOPLAMENTO_REDUTOR"] },
    { name: "TREM_COMPRESSAO", blocks: ["CILINDRO_COMPRESSAO", "PISTAO_ANEIS", "MANCAIS_VIRABREQUIM"] },
    { name: "VALVULAS_PROCESSO", blocks: ["VALVULA_SUCCAO", "VALVULA_DESCARGA"] },
    { name: "AUXILIARES", blocks: ["SISTEMA_LUBRIFICACAO", "SISTEMA_RESFRIAMENTO"] },
    { name: "PROTECOES_CONTROLE", blocks: ["PRESSOSTATOS_TRANSMISSORES", "PAINEL_CONTROLE_INTERTRAVAS"] },
  ]);
});

test("dois gates série podem ser ramos irmãos de um gate paralelo", () => {
  const { nodes, edges } = templateFlow([
    { name: "RAMO_A", blocks: ["MOTOR_A", "BOMBA_A"] },
    { name: "RAMO_B", blocks: ["MOTOR_B", "BOMBA_B"] },
  ], "parallel");
  const byId = new Map(nodes.map((node) => [node.id, node]));
  assert.equal(byId.get("gate:RAMO_A").data.parentGate, "SISTEMA");
  assert.equal(byId.get("gate:RAMO_B").data.parentGate, "SISTEMA");
  assert.ok(byId.get("gate:RAMO_A").position.y < byId.get("gate:RAMO_B").position.y);
  assert.equal(edges.filter((edge) => edge.source === "gate:RAMO_A" && edge.target === "gate:RAMO_B").length, 0);
});


test("excluir o gate raiz mantém blocos e subgates no canvas e descarta arestas inválidas", () => {
  const system = "S1";
  const blocks = [{ name: "B1", model_type: "non_repairable", system }];
  const gates = ["G2", "G3"].map((name) => ({ name, type: "series", k: 1, system }));
  const canvas = {
    version: 3,
    nodes: [],
    edges: [
      { id: "old", source: "gate:G1", target: "gate:G2" },
      { id: "live", source: "gate:G2", target: "gate:G3" },
    ],
    viewport: null,
  };
  const { nodes, edges } = graphToFlow(system, blocks, gates, canvas, null);
  assert.ok(nodes.some((node) => node.id === "block:B1"));
  assert.ok(nodes.some((node) => node.id === "gate:G2"));
  assert.equal(nodes.some((node) => node.id === "system:S1"), false);
  assert.deepEqual(edges.map((edge) => [edge.source, edge.target]), [["gate:G2", "gate:G3"]]);
});

test("a próxima etapa série fica ao lado do gate anterior, preservando seus blocos", () => {
  const system = "S1";
  const gates = ["SERIE_ETAPAS", "SERIE_01", "SERIE_02"].map((name) => ({
    name, type: "series", k: 1, system,
  }));
  const blocks = ["BLK_01", "BLK_02"].map((name) => ({
    name, model_type: "non_repairable", ttf: [1000, 1200], system,
  }));
  const topology = {
    root_gate: { name: "SERIE_ETAPAS", type: "series", k: 1 },
    gates: {
      SERIE_ETAPAS: { name: "SERIE_ETAPAS", type: "series", k: 1, auto_series: true, children: [
        { kind: "gate", name: "SERIE_01" }, { kind: "gate", name: "SERIE_02" },
      ] },
      SERIE_01: { name: "SERIE_01", type: "series", k: 1, children: [
        { kind: "block", name: "BLK_01" }, { kind: "block", name: "BLK_02" },
      ] },
      SERIE_02: { name: "SERIE_02", type: "series", k: 1, children: [] },
    },
  };
  const { nodes, edges } = graphToFlow(system, blocks, gates, undefined, topology);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  assert.equal(byId.get("gate:SERIE_01").parentId, undefined);
  assert.equal(byId.get("gate:SERIE_02").parentId, undefined);
  assert.equal(byId.has("gate:SERIE_ETAPAS"), false);
  assert.ok(byId.get("gate:SERIE_02").position.x > byId.get("gate:SERIE_01").position.x);
  assert.equal(byId.get("block:BLK_01").data.parentGate, "SERIE_01");
  assert.equal(byId.get("block:BLK_02").data.parentGate, "SERIE_01");
  assert.ok(edges.some((edge) => edge.source === "gate:SERIE_01" && edge.target === "gate:SERIE_02"));
});


test("o + do sistema continua após a última etapa sem criar outro agregador", () => {
  const topology = {
    root_gate: { name: "SERIE_ETAPAS", type: "series", k: 1 },
    gates: { SERIE_ETAPAS: { name: "SERIE_ETAPAS", type: "series", k: 1, auto_series: true,
      children: [{ kind: "gate", name: "SERIE_01" }, { kind: "gate", name: "SERIE_02" }] } },
  };
  assert.equal(nextSeriesInsertionSource(topology), "SERIE_02");
  assert.equal(nextSeriesInsertionSource({
    root_gate: { name: "SERIE_01", type: "series", k: 1 },
    gates: { SERIE_01: { name: "SERIE_01", type: "series", k: 1, children: [] } },
  }), "SERIE_01");
});

test("agrupadores série automáticos antigos não aninham as etapas no canvas", () => {
  const system = "SYS_TEST";
  const gateNames = ["SERIE_ETAPAS_02", "SERIE_ETAPAS", "SERIE_01", "SERIE_02", "SERIE_03"];
  const gates = gateNames.map((name) => ({ name, type: "series", k: 1, system }));
  const topology = {
    root_gate: { name: "SERIE_ETAPAS_02", type: "series", k: 1 },
    gates: {
      SERIE_ETAPAS_02: { name: "SERIE_ETAPAS_02", type: "series", k: 1, auto_series: true,
        children: [{ kind: "gate", name: "SERIE_ETAPAS" }, { kind: "gate", name: "SERIE_03" }] },
      SERIE_ETAPAS: { name: "SERIE_ETAPAS", type: "series", k: 1, auto_series: true,
        children: [{ kind: "gate", name: "SERIE_01" }, { kind: "gate", name: "SERIE_02" }] },
      ...Object.fromEntries(["SERIE_01", "SERIE_02", "SERIE_03"].map((name) => [name,
        { name, type: "series", k: 1, children: [] }])),
    },
  };
  const { nodes, edges } = graphToFlow(system, [], gates, undefined, topology);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  assert.equal(byId.has("gate:SERIE_ETAPAS_02"), false);
  assert.equal(byId.has("gate:SERIE_ETAPAS"), false);
  for (const name of ["SERIE_01", "SERIE_02", "SERIE_03"]) {
    assert.equal(byId.get(`gate:${name}`).parentId, undefined);
  }
  assert.ok(byId.get("gate:SERIE_01").position.x < byId.get("gate:SERIE_02").position.x);
  assert.ok(byId.get("gate:SERIE_02").position.x < byId.get("gate:SERIE_03").position.x);
  assert.ok(edges.some((edge) => edge.source === "gate:SERIE_02" && edge.target === "gate:SERIE_03"));
});

test("vista compacta liga séries sem alterar os blocos", () => {
  const {nodes,edges} = templateFlow([{name:"S1",blocks:["A","B"]},{name:"S2",blocks:["C"]}], "series", "compact");
  assert.deepEqual(nodes.map(n=>n.id), ["block:A","block:B","block:C"]);
  assert.deepEqual(edges.map(e=>[e.source,e.target]), [["block:A","block:B"],["block:B","block:C"]]);
  assert.equal(new Set(nodes.map(n=>n.position.y)).size,1);
  assert.equal(nodes[0].data.raw.ttf.length,2);
});

for (const type of ["parallel", "koon"]) {
  test("vista compacta respeita ramos desiguais em "+type, () => {
    const {nodes,edges} = templateFlow([{name:"S1",blocks:["A","B"]},{name:"S2",blocks:["C"]}], type, "compact");
    assert.equal(nodes.length,4);
    assert.equal(nodes.at(-1).data.inputCount,2);
    assert.deepEqual(edges.filter(e=>e.target==="gate:SISTEMA").map(e=>e.source),["block:B","block:C"]);
    assert.ok(nodes[2].position.y >= nodes[1].position.y+84);
  });
}
