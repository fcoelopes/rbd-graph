import {journalUrl,type Journal} from "./journal";
import {useMemo, useRef, useState, type FormEvent} from "react";
import {api, getErrorMessage} from "../../api/client";
import type {Block} from "../../types/api";

type Kind="A"|"BC"|"BD";
type Entry={kind:Kind|""; fef:string; action:string};
type Projection={
  end:number; counts:Record<Kind,number>; estimator:string; beta:number;
  bd_unique:number; bd_beta:number|null; mean_fef:number|null; discovery_rate:number;
  demonstrated_mtbf:number; projected_mtbf:number|null; potential_mtbf:number|null;
  demonstrated_rate:number; projected_rate:number|null; potential_rate:number|null;
  removed_rate:number; unseen_adjustment:number; gain_percent:number|null; warnings:string[];
  modes:{code:string; kind:Kind; events:number; first:number; reduction:number; action:string}[];
};
const empty:Entry={kind:"",fef:"",action:""};
const demo={
  lines:"2; ROT\n6; LUB\n12; SEL\n20; LUB\n25; ISO\n33; SEL\n40; ROT\n57; LUB\n69; ISO\n88; SEL",
  end:"100", fixed:true, name:"",
};
const example = new Map<string,Entry>([
  ["ROT",{kind:"A",fef:"",action:"Monitorar desgaste residual"}],
  ["LUB",{kind:"BC",fef:"",action:"Procedimento de lubrificação revisado"}],
  ["SEL",{kind:"BD",fef:"70",action:"Substituir vedação"}],
  ["ISO",{kind:"BD",fef:"50",action:"Revisar ventilação do motor"}],
]);
function load(block?:Block){
  let t=0;
  return {name:block?.name??"",fixed:block?.observation_end!=null,end:String(block?.observation_end??""),
    lines:block?.ttf.map(dt=>Number((t+=dt).toPrecision(15))+"; ").join("\n")??""};
}
function fmt(x:number|null,unit=""){
  return x==null?"—":x.toLocaleString("pt-BR",{maximumSignificantDigits:6})+unit;
}
function Summary({r}:{r:Projection}){
  const rows:[string,number|null,number|null][]=[
    ["Demonstrado",r.demonstrated_mtbf,r.demonstrated_rate],
    ["Projetado",r.projected_mtbf,r.projected_rate],
    ["Potencial",r.potential_mtbf,r.potential_rate],
  ];
  const max=Math.max(...rows.map(row=>row[1]??0));
  return <section className="extended-result">
    <h3>Projeção após as ações BD</h3>
    <p>{fmt(r.end," h")} · A {r.counts.A} · BC {r.counts.BC} · BD {r.counts.BD} · {r.estimator==="hpp"?"Intensidade constante (HPP)":(r.estimator==="mle"?"β MLE ":"β corrigido ")+fmt(r.beta)}</p>
    <table><thead><tr><th>Configuração</th><th>MTBF (h)</th><th>Falhas/h</th></tr></thead>
      <tbody>{rows.map(([name,mtbf,rate])=><tr key={name}><th>{name}</th>
        <td>{fmt(mtbf)}{mtbf!=null&&<span className="extended-bar" style={{width:100*mtbf/max+"%"}}/>}</td>
        <td>{fmt(rate)}</td></tr>)}</tbody></table>
    <dl><div><dt>Variação do MTBF</dt><dd>{fmt(r.gain_percent,"%")}</dd></div>
      <div><dt>FEF médio · {r.bd_unique} modos BD</dt><dd>{fmt(r.mean_fef==null?null:r.mean_fef*100,"%")}</dd></div>
      <div><dt>β de descoberta corrigido</dt><dd>{fmt(r.bd_beta)}</dd></div>
      <div><dt>Descoberta de modos BD</dt><dd>{fmt(r.discovery_rate,"/h")}</dd></div></dl>
    {r.warnings.map(w=><p role="alert" key={w}>{w}</p>)}
    <p>O potencial desconta {fmt(r.removed_rate,"/h")} pelas correções BD. A projeção acrescenta {fmt(r.unseen_adjustment,"/h")} pelos modos ainda não observados.</p>
    <details><summary>Contribuições e ações por modo</summary>
      <table><thead><tr><th>Modo</th><th>Falhas</th><th>1ª falha (h)</th><th>Redução bruta /h</th></tr></thead>
        <tbody>{r.modes.map(m=><tr key={m.code}><th>{m.code} · {m.kind}<small>{m.action}</small></th>
          <td>{m.events}</td><td>{fmt(m.first)}</td><td>{m.kind==="BD"?fmt(m.reduction):"—"}</td></tr>)}</tbody></table>
    </details>
  </section>;
}

export function CrowExtended({assets,selected}:{assets:Block[];selected?:string}){
  const [input,setInput]=useState(()=>load(assets.find(b=>b.name===selected)??assets[0]));
  const [catalog,setCatalog]=useState(new Map<string,Entry>());
  const [estimator,setEstimator]=useState("corrected");
  const [result,setResult]=useState<Projection|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const output=useRef<HTMLDivElement>(null);
  const {events,codes,counts,invalid}=useMemo(()=>{
    const events:number[]=[],codes:string[]=[],counts=new Map<string,number>();
    let invalid=0;
    input.lines.split("\n").forEach((line,i)=>{
      if(!line.trim())return;
      const [time,code,extra]=line.split(/[;\t]/).map(v=>v.trim());
      const t=Number(time.replace(",","."));
      if(!(t>0&&Number.isFinite(t))||!code||extra!==undefined){invalid ||= i+1;return;}
      events.push(t);codes.push(code);counts.set(code,(counts.get(code)??0)+1);
    });
    return {events,codes,counts,invalid};
  },[input.lines]);
  function clear(){setResult(null);setError("");}
  function patch(code:string,change:Partial<Entry>){
    setCatalog(old=>new Map(old).set(code,{...(old.get(code)??empty),...change}));
  }
  async function importJournal(){
    const block=assets.find(b=>b.name===input.name);
    if(!block)return;
    clear();setBusy(true);
    try{
      const {data}=await api.get<Journal>(journalUrl(block.system,block.name));
      const entries=new Map<string,Entry>();
      let time=0;
      const lines=data.events.map(e=>{
        time+=e.time;
        const prior=entries.get(e.code)??empty;
        if(e.code)entries.set(e.code,{kind:e.kind||prior.kind,action:e.action||prior.action,
          fef:e.fef==null?prior.fef:String(Number((e.fef*100).toPrecision(12)))});
        return Number(time.toPrecision(15))+"; "+e.code;
      });
      setCatalog(entries);setInput({...load(block),lines:lines.join("\n")});
    }catch(e){setError(getErrorMessage(e))}finally{setBusy(false)}
  }
  async function run(e:FormEvent){
    e.preventDefault();clear();
    if(invalid)return setError("Confira o tempo e o código na linha "+invalid+".");
    if(events.length<2)return setError("Informe pelo menos duas falhas.");
    const modes=[...counts.keys()].map(code=>{
      const {kind,fef,action}=catalog.get(code)??empty;
      return {code,kind,action,fef:kind==="BD"?Number(fef)/100:null};
    });
    setBusy(true);
    try{
      const response=await api.post<Projection>("/systems/analysis/rga/extended",
        {events,codes,modes,end:input.fixed?Number(input.end):null,estimator});
      setResult(response.data);
    }catch(err){setError(getErrorMessage(err));}
    finally{
      setBusy(false);
      requestAnimationFrame(()=>output.current?.scrollIntoView({block:"nearest"}));
    }
  }
  return <form className="extended-form" onChange={clear} onSubmit={run}>
    <fieldset disabled={busy}>
      <div className="rga-body">
        <div className="extended-source">
          <label>Origem do histórico<select value={input.name} onChange={e=>{
            setInput(load(assets.find(b=>b.name===e.target.value)));setCatalog(new Map());
          }}>
            {assets.map(b=><option key={b.name}>{b.name}</option>)}<option value="">Entrada manual</option>
          </select></label>
          {input.name&&<button type="button" onClick={importJournal}>Carregar registros FRACAS</button>}
          <label>TTE (h) e código por linha<textarea rows={9} required placeholder={"2,7; VED\n10,3; ISO"}
            value={input.lines} onChange={e=>setInput({...input,lines:e.target.value})}/></label>
          <small>Edite a cópia dos tempos. Separe hora e código por ponto e vírgula ou tabulação. Repita o código nas reincidências.</small>
          <label>Encerramento do estudo<select value={input.fixed?"time":"failure"} onChange={e=>setInput({...input,fixed:e.target.value==="time"})}>
            <option value="failure">Por falha</option><option value="time">Por tempo</option>
          </select></label>
          {input.fixed&&<label>Exposição (h)<input type="number" required min="0.000000001" step="any" value={input.end} onChange={e=>setInput({...input,end:e.target.value})}/></label>}
          <label>Ajuste global com BC<select value={estimator} onChange={e=>setEstimator(e.target.value)}>
            <option value="corrected">β corrigido</option><option value="mle">Máxima verossimilhança</option>
          </select></label>
          <button type="button" onClick={()=>{clear();setInput(demo);setCatalog(example);setEstimator("corrected");}}>Carregar exemplo fictício</button>
          <small>Estudo temporário. Os dados do diagrama permanecem intactos.</small>
        </div>
        <section className="rga-output">
          <h3>Modos e ações corretivas</h3>
          <p><b>A</b> · tolerado. <b>BC</b> · corrigido durante o ensaio. <b>BD</b> · correção adiada. Informe a redução esperada de falhas (FEF) apenas para BD.</p>
          <div className="rga-context">{events.length} eventos identificados · {counts.size} modos distintos</div>
          <div className="extended-catalog">
            {[...counts].map(([code,n])=>{
              const m=catalog.get(code)??empty;
              return <div key={code} className="extended-row">
                <strong>{code} <small>× {n}</small></strong>
                <label>Classe<select required aria-label={"Classe "+code} value={m.kind} onChange={e=>patch(code,{kind:e.target.value as Kind})}>
                  <option value="">Escolha</option>{["A","BC","BD"].map(k=><option key={k}>{k}</option>)}
                </select></label>
                <label>Ação corretiva<input aria-label={"Ação "+code} maxLength={300} value={m.action} placeholder="Opcional"
                  onChange={e=>patch(code,{action:e.target.value})}/></label>
                {m.kind==="BD"&&<label>FEF (%)<input aria-label={"FEF "+code} type="number" required min={0} max={100} step="any"
                  value={m.fef} onChange={e=>patch(code,{fef:e.target.value})}/></label>}
              </div>;
            })}
          </div>
          <button type="submit">{busy?"Calculando…":"Projetar MTBF"}</button>
          <div ref={output} aria-live="polite">
            {error&&<p role="alert">{error}</p>}
            {result&&<Summary r={result}/>}
          </div>
        </section>
      </div>
    </fieldset>
  </form>;
}
