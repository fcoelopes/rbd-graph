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
const {restoreDirect,canWire,wire,organize,simplifyParallelLayer,start,end} = await load("direct-flow");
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

test("simplifica duas camadas paralelas com uma junção persistida",()=>{
  const items=["a","f","b","c","d","e"].map(name=>({name,ttf:[10,20],model_type:"non_repairable"}));
  const ids=Object.fromEntries(items.map(item=>[item.name,"block:"+item.name]));
  const {nodes}=restoreDirect(items,[],{nodes:[],edges:[]});
  const dense=[..."af"].map(name=>wire(start,ids[name]));
  for (const source of "af") for (const target of "bcd") dense.push(wire(ids[source],ids[target]));
  for (const source of "bcd") dense.push(wire(ids[source],ids.e));
  dense.push(wire(ids.e,end));
  const result=simplifyParallelLayer(nodes,dense,"junction:af");
  assert.ok(result);
  assert.equal(result.nodes.length,nodes.length+1);
  assert.equal(result.edges.length,dense.length-1);
  assert.equal(result.edges.filter(edge=>edge.target==="junction:af").length,2);
  assert.equal(result.edges.filter(edge=>edge.source==="junction:af").length,3);
  assert.equal(simplifyParallelLayer(result.nodes,result.edges,"junction:other"),null);
  const saved=flowToCanvas(result.nodes,result.edges,{x:0,y:0,zoom:1});
  const restored=restoreDirect(items,[],JSON.parse(JSON.stringify(saved)));
  assert.deepEqual(restored.nodes,result.nodes);
  assert.deepEqual(restored.edges,result.edges);
});

test("ponto antigo de 32 px mantém o centro ao abrir com 12 px",()=>{
  const canvas={
    nodes:[{id:"junction:old",type:"junction",position:{x:100,y:200},style:{width:32,height:32}}],
    edges:[],
  };
  const {nodes}=restoreDirect([],[],canvas);
  const point=nodes.find(node=>node.id==="junction:old");
  assert.deepEqual(point.position,{x:110,y:210});
  assert.deepEqual(point.style,{width:12,height:12});
});

const {templateFlow} = await load("direct-flow");
const {equipmentTemplates} = await load("../data/equipment-templates");
function serialize(flow) {
  const saved = JSON.parse(JSON.stringify({...flowToCanvas(flow.nodes,flow.edges,{x:0,y:0,zoom:1}),viewport:null}));
  // The API lists assets by name. Identity and coordinates must survive any row order.
  saved.nodes.sort((a,b)=>a.id.localeCompare(b.id));
  return saved;
}

test("sistema vazio nasce com dois terminais, sem ligação fictícia",()=>{
  const saved=serialize(restoreDirect([],[],{nodes:[],edges:[]}));
  assert.equal(saved.version,4);
  assert.deepEqual(saved.nodes.map(n=>n.id),[end,start]);
  assert.deepEqual(saved.edges,[]);
});

for(const template of equipmentTemplates) {
  test("canvas v4 reabre sem perder conexões ou dados: "+template.id,()=>{
    const blocks=template.blocks.map(({gate,position,modes,...b})=>({...b,system:"demo"}));
    const saved=serialize(templateFlow(template,blocks,[]));
    assert.equal(saved.version,4);
    assert.equal(saved.interpretation,"canvas");
    assert.ok(saved.nodes.every(n=>["terminal","junction","block"].includes(n.type)));
    const loaded=restoreDirect(blocks,[],saved);
    assert.deepEqual(serialize(loaded),saved);
    assert.deepEqual(loaded.nodes.filter(n=>n.type==="block").map(n=>n.data.raw),blocks);
    const links=saved.edges.map(e=>[e.source,e.target]);
    if(template.id==="mixed-figure-2-2"){
      const upper="junction:PAR_CD_E",lower="junction:PAR_GH",merge="junction:PAR_RAMOS";
      assert.deepEqual(links,[[start,"block:a"],["block:a","block:b"],["block:b","block:c"],
        ["block:c","block:d"],["block:b","block:e"],["block:d",upper],["block:e",upper],
        ["block:a","block:g"],["block:a","block:h"],["block:g",lower],["block:h",lower],
        [lower,"block:f"],[upper,merge],["block:f",merge],[merge,"block:k"],["block:k",end]]);
    } else {
      const ids=[start,...blocks.map(b=>"block:"+b.name),end];
      assert.deepEqual(links,ids.slice(1).map((id,i)=>[ids[i],id]));
    }
  });
}

test("votações preservam k e rejeitam valores inválidos",()=>{
  for(const k of [0,1,2,3,4]){
    const gate={name:"V",type:"koon",k,system:"S"};
    const template={rootGate:gate,gates:[],gateLinks:[],blocks:blocks.map(b=>({...b,gate:"V"}))};
    const build=()=>templateFlow(template,blocks,[gate]);
    if(k<1||k>3){assert.throws(build,/Votação/);continue;}
    const saved=serialize(build());
    const reopened=restoreDirect(blocks,[gate],saved);
    assert.equal(reopened.nodes.find(n=>n.type==="join").data.raw.k,k);
    assert.equal(reopened.edges.filter(e=>e.target==="gate:V").length,3);
    assert.deepEqual(serialize(reopened),saved);
  }
});
