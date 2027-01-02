export type Occurrence = {
  id:string; time:number; date_at:string|null; ttr:number|null; code:string;
  kind:""|"A"|"BC"|"BD"; fef:number|null; action:string; cause:string; notes:string;
};
export type Reading = {value:string; start?:number|null; stop?:number|null; observation?:number|null; censored?:boolean};
export type Variable = {
  name:string; unit:string; kind:"numeric"|"category"|"binary"; scope:"local"|"system";
  basis:"fixed"|"observation"|"interval"; readings:Reading[];
};
export type Journal = {revision:string;events:Occurrence[];variables:Variable[]};
export function journalUrl(system:string,block:string,mode=""){
  return "/systems/"+encodeURIComponent(system)+"/blocks/"+encodeURIComponent(block)+"/occurrences"+
    (mode?"?mode="+encodeURIComponent(mode):"");
}

export function parseReadings(text:string,basis:Variable["basis"]):Reading[]{
  const rows=text.trim().split(/\r?\n/);
  const columns={fixed:1,observation:2,interval:3}[basis];
  const sep=rows[0].includes("\t")?"\t":rows[0].includes(";")?";":",";
  const header={fixed:"valor",observation:"observação",interval:"início"}[basis];
  if(rows.length>1 && rows[0].split(sep)[0].trim().toLowerCase()===header) rows.shift();
  let last=0;
  return rows.map((line,i)=>{
    const cells=(columns===1?[line]:line.split(sep)).map(s=>s.trim());
    if(cells.length!==columns||cells.some(x=>!x)) throw Error("Revise as colunas da linha "+(i+1));
    const value=cells[columns-1];
    if(basis==="observation"){
      if(!/^[FC]?[1-9]\d*$/i.test(cells[0])) throw Error("Use F1 para falha ou C1 para censura.");
      return {value,observation:Number(cells[0].replace(/^[FC]/i,"")),censored:/^C/i.test(cells[0])};
    }
    if(basis==="interval"){
      const [start,stop]=cells.map(x=>Number(x.replace(",",".")));
      if(!(start>=last && stop>start && Number.isFinite(stop))) throw Error("Intervalo inválido ou sobreposto na linha "+(i+1));
      last=stop;
      return {value,start,stop};
    }
    return {value};
  });
}
