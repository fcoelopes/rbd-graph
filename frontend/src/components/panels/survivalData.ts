export type Feature={name:string;kind:"numeric"|"category"|"binary";unit:string};
export type Observation={label:string;stop:number;event:number;values:string[];start?:number;subject?:string};
export type Dataset={rows:Observation[];features:Feature[];excluded:string[];reason?:string;mission:number};
export const example="tempo;evento;carga\n4;1;2\n5;1;4\n5;1;3\n7;0;4\n8;1;2\n9;0;1\n11;1;3\n13;1;2\n14;0;4\n15;1;1\n16;1;2\n18;1;3\n19;0;3\n20;1;1\n21;0;2\n24;1;4\n25;1;1\n27;0;3\n30;1;1\n32;0;2";
export function parseStudy(text:string,mission:number):Dataset{
  const lines=text.trim().split(/\r?\n/);
  const delimiter=lines[0].includes("\t")?"\t":lines[0].includes(";")?";":",";
  const cells=(s:string)=>s.split(delimiter).map(c=>c.trim());
  const head=cells(lines[0]);
  const long=head[0].toLowerCase()==="id";
  const expected=long?["id","inicio","fim","evento"]:["tempo","evento"];
  if(expected.some((col,i)=>head[i]?.toLowerCase().replace("í","i")!==col)||head.length<=expected.length)
    throw Error("Confira o cabeçalho e inclua pelo menos uma covariável.");
  const names=head.slice(expected.length);
  if(names.some(x=>!x)||new Set(names).size!==names.length)throw Error("Revise os nomes das covariáveis.");
  if(lines.length<4||lines.length>10001)throw Error("Use de 3 a 10.000 registros.");
  const rows=lines.slice(1).map((line,i)=>{
    const c=cells(line);
    const stop=Number(c[expected.length-2]?.replace(",","."));
    const start=long?Number(c[1]?.replace(",",".")):0;
    const event=c[expected.length-1];
    if(c.length!==head.length||c.some(x=>!x)||!Number.isFinite(stop)||!(stop>start&&start>=0)||!["0","1"].includes(event))
      throw Error("Confira os dados da linha "+(i+2)+".");
    return {label:long?c[0]+" · "+start+"–"+stop:"L"+(i+1),subject:long?c[0]:"",start,stop,event:Number(event),values:c.slice(expected.length)};
  });
  const features:Feature[]=names.map((name,i)=>({name,unit:"",kind:rows.every(r=>Number.isFinite(Number(r.values[i].replace(",","."))))?"numeric":"category"}));
  return {rows,features,mission,excluded:[]};
}
