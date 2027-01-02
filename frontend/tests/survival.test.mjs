import { readFile } from "node:fs/promises";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
const source = await readFile(new URL("../src/components/panels/survivalData.ts", import.meta.url),"utf8");
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const {parseStudy,example}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
test("exemplo com empates e censuras",()=>{
  const d=parseStudy(example,15);
  assert.equal(d.rows.length,20);
  assert.equal(d.rows.filter(r=>r.event).length,13);
  assert.equal(d.features[0].kind,"numeric");
});
test("intervalos por unidade, vírgula decimal e categorias",()=>{
  const d=parseStudy("id;início;fim;evento;X;marca\nA;0;2,5;0;1,2;Z\nA;2,5;5;1;2;Z\nB;0;6;0;4;B",8);
  assert.equal(d.rows[1].start,2.5);
  assert.equal(d.features[1].kind,"category");
  assert.throws(()=>parseStudy("tempo;evento;x\n1;1;2\n2;2;3\n3;1;5",1));
});
