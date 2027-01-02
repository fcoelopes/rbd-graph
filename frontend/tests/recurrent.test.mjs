import {readFile} from "node:fs/promises";
import {test} from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
const compile=async name=>{
  const source=await readFile(new URL("../src/components/panels/"+name+".ts",import.meta.url),"utf8");
  return ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
};
const url=js=>"data:text/javascript;base64,"+Buffer.from(js).toString("base64");
const moduleText=(await compile("recurrentData")).replace("./survivalData",url(await compile("survivalData")));
const {fleetExample,recurrentCSV}=await import(url(moduleText));
test("frota preserva eventos recorrentes e final sem falha",()=>{
  const d=recurrentCSV(fleetExample(),10);
  assert.equal(d.units.length,10);
  assert.equal(d.rows.reduce((n,r)=>n+r.event,0),24);
  for(const id of d.units){
    const rows=d.rows.filter(r=>r.subject===id);
    assert.equal(rows.at(-1).event,0);
    assert.equal(rows.at(-1).stop,40);
  }
});
test("recorrência exige identificação e relógio operacional",()=>{
  assert.throws(()=>recurrentCSV("tempo;evento;carga\n1;1;5\n2;1;5\n3;1;3",1));
  const d=recurrentCSV("id;inicio;fim;evento;carga\nA;0;1;1;3\nA;1;2;1;4\nA;2;3;0;5",1);
  assert.equal(d.units.length,1);
});
