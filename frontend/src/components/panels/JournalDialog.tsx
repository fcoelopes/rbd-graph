import {useEffect,useRef,useState,type FormEvent} from "react";
import {api,getErrorMessage} from "../../api/client";
import type {Block} from "../../types/api";
import {journalUrl,parseReadings,type Journal,type Occurrence,type Variable} from "./journal";
import "./journal.css";

const blank:Variable={name:"",unit:"",scope:"local",basis:"fixed",kind:"numeric",readings:[]};
const headers={fixed:"valor",observation:"observação;valor",interval:"início;fim;valor"};
function lines(v:Variable){
  return v.readings.map(r=>v.basis==="fixed"?r.value:v.basis==="interval"?
    [r.start,r.stop,r.value].join(";"):(r.censored?"C":"F")+r.observation+";"+r.value).join("\n");
}
function ReadingPreview({text,basis}:{text:string;basis:Variable["basis"]}){
  if(!text.trim()||basis==="fixed")return null;
  try{
    const rows=parseReadings(text,basis);
    return <div className="journal-preview">
      <small>{rows.length} registros · prévia das primeiras 10 linhas</small>
      <table><thead><tr>{headers[basis].split(";").map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.slice(0,10).map((r,i)=><tr key={i}>
          {basis==="interval"?<><td>{r.start}</td><td>{r.stop}</td></>:<td>{r.censored?"C":"F"}{r.observation}</td>}
          <td>{r.value}</td>
        </tr>)}</tbody></table>
    </div>;
  }catch(e){return <small>{getErrorMessage(e)}</small>}
}
type Props={block:Block;system:string;mode:string;onClose:()=>void;onSaved:()=>void;variables:boolean};

export function JournalDialog({block,system,mode,onClose,onSaved,variables}:Props){
  const ref=useRef<HTMLDialogElement>(null);
  const [data,set]=useState<Journal>();
  const [index,select]=useState(-1);
  const [busy,wait]=useState(false);
  const [error,fail]=useState("");
  const [v,change]=useState(blank);
  const [text,write]=useState("");
  const url=journalUrl(system,block.name,mode);
  const crow=block.model_type==="repairable_crow";
  const repair=["repairable_crow","replaceable","repairable_failure_modes"].includes(block.model_type);
  const [tte,cumulative]=useState(false);
  const current=data?.events[index];
  const previous=data?.events.slice(0,index===-1?undefined:index).reduce((sum,e)=>sum+e.time,0)??0;
  useEffect(()=>{
    let live=true;
    const d=ref.current!;
    d.showModal();
    api.get<Journal>(url).then(r=>{if(live)set(r.data)}).catch(e=>{if(live)fail(getErrorMessage(e))});
    return ()=>{live=false;d.close()};
  },[url]);
  function edit(i:number){
    select(i);fail("");
    const variable=data?.variables[i]??blank;
    change(variable);write(lines(variable));
  }
  async function save(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!data || busy)return;
    const fields=new FormData(event.currentTarget);
    const field=(key:string)=>String(fields.get(key)??"").trim();
    const next=structuredClone(data);
    wait(true);fail("");
    try{
      if(variables){
        const item={...v,readings:parseReadings(text,v.basis)};
        if(index<0)next.variables.push(item);else next.variables[index]=item;
      }else{
        const time=Number(field("time"))-(tte?previous:0);
        if(!(time>0))throw Error("O tempo deve superar o evento anterior.");
        const item:Occurrence={
          id:current?.id??crypto.randomUUID(),time,date_at:field("date")||null,
          ttr:field("ttr")?Number(field("ttr")):null,code:mode||field("code"),
          cause:field("cause"),action:field("action"),notes:field("notes"),
          kind:field("kind") as Occurrence["kind"],fef:field("fef")?Number(field("fef"))/100:null,
        };
        if(index<0)next.events.push(item);else next.events[index]=item;
      }
      // Avoid sending optional empty fields for every row of a legacy batch.
      const events=next.events.map(e=>Object.fromEntries(
        Object.entries(e).filter(([,value])=>value!==null && value!=="")
      ));
      await api.put(url,{...next,events});
      onSaved();
    }catch(e){fail(getErrorMessage(e));wait(false)}
  }
  const title=variables?"Covariáveis":"Registrar falha";
  let epoch=0;
  return <dialog className="journal" ref={ref} aria-label={title} onCancel={e=>{e.preventDefault();if(!busy)onClose()}}>
    <header><div><small>{block.name}{mode&&" / "+mode}</small><h2>{title}</h2></div>
      <button type="button" disabled={busy} onClick={onClose}>Fechar</button></header>
    {error&&<p role="alert">{error}</p>}
    {!data&&!error&&<p>Carregando histórico…</p>}
    {data&&<div className="journal-grid">
      <section><h3>{variables?"Variáveis":"Histórico"} · {variables?data.variables.length:data.events.length}</h3>
        <button disabled={busy} onClick={()=>edit(-1)}>+ {variables?"Nova variável":"Nova falha"}</button>
        <div className="journal-list">
        {variables?data.variables.map((x,i)=><button key={i} aria-pressed={index===i} disabled={busy} onClick={()=>edit(i)}>
          {x.name} {x.unit} <small>{x.scope==="system"?"Sistema":"Local"} · {x.readings.length} valores</small></button>):
        data.events.map((x,i)=>{
          epoch+=x.time;
          return <button key={x.id} aria-pressed={index===i} disabled={busy} onClick={()=>edit(i)}>
            F{i+1} · {Number(x.time.toPrecision(12))} h {x.code} {x.kind}
            <small>{crow&&"Σ "+Number(epoch.toPrecision(12))+" h "}{x.date_at} {x.ttr!=null&&" · TTR "+x.ttr+" h"}</small>
          </button>
        })}
        </div></section>
      <form key={index} onSubmit={save}>
        <fieldset disabled={busy}>
        {variables?<><label>Nome<input required maxLength={80} value={v.name} onChange={e=>change({...v,name:e.target.value})}/></label>
          <label>Unidade<input value={v.unit} onChange={e=>change({...v,unit:e.target.value})}/></label>
          <label>Tipo<select value={v.kind} onChange={e=>change({...v,kind:e.target.value as Variable["kind"]})}>
            <option value="numeric">Numérica</option><option value="category">Categórica</option><option value="binary">Binária · 0 ou 1</option></select></label>
          <label>Escopo<select disabled={index>=0} value={v.scope} onChange={e=>change({...v,scope:e.target.value as Variable["scope"],basis:"fixed"})}>
            <option value="local">{mode?"Neste modo":"Neste bloco"}</option><option value="system">Todos os blocos do sistema</option></select></label>
          <label>Registro<select value={v.basis} onChange={e=>change({...v,basis:e.target.value as Variable["basis"]})}>
            <option value="fixed">Fixo</option>{v.scope==="local"&&<option value="observation">Por observação</option>}
            <option value="interval">Intervalos (h)</option></select></label>
          {v.scope==="system"&&<small>As alterações valem para todo o sistema. Use a mesma origem de tempo.</small>}
          <label>{headers[v.basis]}<textarea required rows={5} value={text} placeholder={{fixed:"SKF",interval:"0;100;65\n100;180;72",observation:"F1;85\nC1;58"}[v.basis]} onChange={e=>write(e.target.value)}/></label>
          {v.basis==="observation"&&<small>F1 = primeira falha · C1 = primeira suspensão na ordem do lote.</small>}
          <label>Importar CSV simples<input type="file" accept=".csv,.tsv,.txt" onChange={async e=>{
            const file=e.target.files?.[0];if(file)try{write(await file.text())}catch{fail("Falha na leitura do arquivo.")}
          }}/></label>
          <ReadingPreview text={text} basis={v.basis}/>
          <small>Os dados ficam disponíveis para análise futura. O ajuste atual não usa covariáveis.</small>
        </>:<>
          {crow&&<label>Formato<select value={tte?"tte":"tbf"} onChange={e=>cumulative(e.target.value==="tte")}>
            <option value="tbf">TBF · intervalo</option><option value="tte">TTE · acumulado</option></select></label>}
          {crow&&<small>Exposição anterior · {Number(previous.toPrecision(12))} h</small>}
          <label>{crow?(tte?"TTE":"TBF"):"TTF"} (h)<input key={String(tte)} type="number" step="any" name="time" required min={tte?previous:0} defaultValue={current?current.time+(tte?previous:0):""}/></label>
          <details open={!!current}><summary>Detalhes da ocorrência</summary>
            <label>Data<input type="date" name="date" defaultValue={current?.date_at??""}/></label>
            {repair&&<label>TTR (h)<input type="number" step="any" min="0" name="ttr" defaultValue={current?.ttr??""}/></label>}
            {!mode&&<label>Modo de falha<input name="code" maxLength={80} defaultValue={current?.code}/></label>}
            <label>Causa<input name="cause" defaultValue={current?.cause}/></label>
            <label>Ação corretiva<input name="action" defaultValue={current?.action}/></label>
            <label>Classe RGA<select name="kind" defaultValue={current?.kind}>
              <option value="">Sem classificação</option><option>A</option><option>BC</option><option>BD</option></select></label>
            <label>FEF · apenas BD (%)<input name="fef" type="number" min="0" max="100" step="any" defaultValue={current?.fef==null?"":Number((current.fef*100).toPrecision(12))}/></label>
            <label>Observações<textarea name="notes" defaultValue={current?.notes}/></label>
          </details>
          <small>{crow&&current?"Alterar o intervalo desloca as falhas seguintes. ":""}Os TTRs antigos permanecem sem vínculo.</small>
        </>}
        <button type="submit">{busy?"Salvando…":index>=0?"Salvar alterações":variables?"Salvar covariável":"Salvar falha"}</button>
        </fieldset>
      </form>
    </div>}
  </dialog>;
}
