import { readFile } from "node:fs/promises";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
const source = await readFile(new URL("../src/components/panels/comparison.ts", import.meta.url),"utf8");
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const {comparison}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
const a={model:"repairable_crow",scenario:"operational",t:100,bx:10,exposure:620,
  failures:22,reliability:.25,beta:.6,mttf:45,availability:0,life:100};
function compare(changes){
  return Object.fromEntries(comparison(a,{...a,...changes}).map(row=>[row.key,row]));
}
test("missões diferentes preservam apenas diferenças comparáveis",()=>{
  const r=compare({t:200,failures:23,beta:.7,reliability:.1});
  assert.equal(r.reliability.delta,null);
  assert.equal(r.mttf.delta,0);
  assert.equal(r.failures.delta,1);
  assert.ok(r.beta.delta>0);
});
test("percentil, cenário, ausências e zeros",()=>{
  assert.equal(compare({bx:50}).life.delta,null);
  assert.equal(compare({scenario:"rga_frozen"}).reliability.delta,null);
  assert.equal(compare({availability:null}).availability.delta,null);
  assert.equal(compare({availability:.95}).availability.delta,.95);
  assert.equal(compare({reliability:.5}).reliability.delta,.25);
});
