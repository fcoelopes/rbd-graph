import { readFile } from "node:fs/promises";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
const source = await readFile(new URL("../src/utils/crow.ts", import.meta.url),"utf8");
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const {intervals,epochs}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
test("ReliaSoft TTE e TBF preservam exposição e ordem",()=>{
  const data=[2.7,10.3,12.5,30.6,57,61.3,80,109.5,125,128.6,143.8,167.9,229.2,296.7,320.6,328.2,366.2,396.7,421.1,438.2,501.2,620];
  const gaps=intervals(data,true);
  assert.deepEqual(epochs(gaps),data);
  assert.deepEqual(intervals(gaps,false),gaps);
  assert.equal(gaps.length,22);
  for(const invalid of [[1,1],[2,1],[0,1],[NaN]]) assert.throws(()=>intervals(invalid,true));
});
