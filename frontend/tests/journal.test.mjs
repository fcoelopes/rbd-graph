import { readFile } from "node:fs/promises";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
const source = await readFile(new URL("../src/components/panels/journal.ts", import.meta.url),"utf8");
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const {parseReadings,journalUrl}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
test("intervalos CSV e decimal brasileiro",()=>{
  assert.deepEqual(parseReadings("início;fim;valor\r\n0;100;2,5\r\n100;250;3","interval"),
    [{start:0,stop:100,value:"2,5"},{start:100,stop:250,value:"3"}]);
  assert.throws(()=>parseReadings("0,2,5\n1,3,6","interval"));
});
test("lote com suspensões e falhas",()=>{
  assert.deepEqual(parseReadings("F1\tA\nC1\tB","observation"),
    [{observation:1,censored:false,value:"A"},{observation:1,censored:true,value:"B"}]);
  assert.throws(()=>parseReadings("0;A","observation"));
  assert.equal(journalUrl("S","A","X & Y"),"/systems/S/blocks/A/occurrences?mode=X%20%26%20Y");
});
