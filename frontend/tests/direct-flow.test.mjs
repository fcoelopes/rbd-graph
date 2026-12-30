import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

async function load(name) {
  const code = await readFile(new URL("../src/utils/"+name+".ts", import.meta.url), "utf8");
  const js = ts.transpileModule(code, {
    compilerOptions: {module:ts.ModuleKind.ESNext, target:ts.ScriptTarget.ES2022}
  }).outputText;
  return import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
}
const {restoreDirect,canWire,wire,organize,start,end} = await load("direct-flow");
const {flowToCanvas} = await load("flow-to-canvas");
const blocks = ["A","B","C"].map(name=>({name,ttf:[10,20],model_type:"non_repairable"}));
const a="block:A", b="block:B", c="block:C";
const edges=[wire(start,a),wire(a,b),wire(a,c),wire(b,end),wire(c,end)];

test("conecta ativos diretamente e recusa ciclos, repetição e terminais invertidos",()=>{
  assert.ok(canWire([],a,b));
  for (const [x,y] of [[a,a],[b,a],[a,b],[end,b],[b,start]]) assert.equal(canWire(edges,x,y),false);
});
test("organizar preserva ramais, posição e TTF após salvar e reabrir",()=>{
  const {nodes} = restoreDirect(blocks,[],{nodes:[],edges:[]});
  const arranged=organize(nodes,edges);
  const find=id=>arranged.find(n=>n.id===id);
  assert.equal(find(b).position.x,find(c).position.x);
  assert.ok(Math.abs(find(b).position.y-find(c).position.y)>=find(b).style.height);
  const saved=flowToCanvas(arranged,edges,{x:0,y:0,zoom:1});
  assert.equal(saved.version,4);
  const restored=restoreDirect(blocks,[],JSON.parse(JSON.stringify(saved)));
  assert.deepEqual(restored.nodes,arranged);
  assert.deepEqual(restored.edges,edges);
  assert.equal(flowToCanvas([],[],null).version,3);
});
test("cartões ampliados não colidem com o terminal final no layout inicial",()=>{
  const {nodes}=restoreDirect(blocks,[],{nodes:[],edges:[]});
  const last=nodes.find(n=>n.id===c);
  const finish=nodes.find(n=>n.id===end);
  assert.ok(last.position.x+last.style.width < finish.position.x);
  assert.equal(last.style.height,116);
});
test("apagar ligação não recria o fio salvo nem apaga o ativo",()=>{
  const {nodes}=restoreDirect(blocks,[],{nodes:[],edges:[]});
  const flow=restoreDirect(blocks,[],flowToCanvas(nodes,edges.slice(1),null));
  assert.equal(flow.edges.length,4);
  assert.equal(flow.nodes.length,5);
});
