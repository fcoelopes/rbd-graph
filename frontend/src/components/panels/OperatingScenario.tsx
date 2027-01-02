import {createContext,useContext,useState} from "react";
import {useResultsStore} from "../../store/results";
import {getErrorMessage} from "../../api/client";
import type {Feature} from "./survivalData";
import "./operating.css";

export type StudyInput={model:string;mission:number;features:Feature[];profiles:number[];
  rows:{values:string[];stop:number;event:number;subject?:string}[];age?:number};
export type Binding={block:string;study:StudyInput;values:string[];order:number;age:number};
type Importance={birnbaum:number;criticality:number};
type Probabilities={R:number;availability:number|null};
type Run=Probabilities&{components:Record<string,Probabilities&{
  reliability_importance:Importance;availability_importance:Importance|null}>};
export type ConditionalResult=Run&{original:Run;t:number;profiles:Record<string,{
  model:string;warnings:string[];age?:number;expected?:number;intensity?:number|null}>};
export const ScenarioContext=createContext<null|{
  block:string;crow:boolean;mission:number;apply:(binding:Binding,t:number)=>Promise<void>
}>(null);
const names:Record<string,string>={ag:"Andersen–Gill",pwp_total:"PWP total",pwp_gap:"PWP gap",
  nhpp:"NHPP",cox:"Cox PH",weibull_ph:"Weibull PH",weibull_aft:"Weibull AFT",lognormal_aft:"Lognormal AFT"};
const fmt=(x:number)=>x.toLocaleString("pt-BR",{maximumSignificantDigits:5});
const pct=(x:number|null)=>x==null?"—":fmt(x*100)+"%";

export function ApplyProfile({study,onClose}:{study:StudyInput;onClose:()=>void}){
  const scenario=useContext(ScenarioContext);
  const [index,pick]=useState(study.profiles[0]);
  const [values,edit]=useState(study.rows[index].values);
  const [age,clock]=useState(String(study.age??0));
  const [order,rank]=useState("1");
  const [mission,time]=useState(String(study.model==="nhpp"||study.age==null?study.mission:scenario?.mission??1));
  const [busy,wait]=useState(false);
  const [error,fail]=useState("");
  if(!scenario)return null;
  if(scenario.crow!==(study.age!=null))return <p>Escolha um modelo compatível com o bloco para aplicar ao RBD.</p>;
  const pwp=study.model.startsWith("pwp");
  async function apply(){
    if(!scenario)return;
    wait(true);fail("");
    try{
      if(!(Number(mission)>0)||!age||Number(age)<0||!Number.isInteger(Number(order))||Number(order)<1)
        throw Error("Confira a missão, idade e ordem da falha.");
      await scenario.apply({block:scenario.block,study,values,age:Number(age),order:Number(order)},Number(mission));
      onClose();
    }catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  return <fieldset className="operating-edit" disabled={busy} onChange={e=>e.stopPropagation()}>
    <h3>Aplicar ao RBD · {scenario.block}</h3>
    <p>O cenário recalcula o diagrama atual para a missão abaixo. Mantém os demais perfis ativos e não grava um snapshot.</p>
    {!!study.features.length&&<label>Perfil de partida<select value={index} onChange={e=>{
      const i=Number(e.target.value);pick(i);edit(study.rows[i].values);
    }}>{study.rows.map((r,i)=><option key={i} value={i}>{i===study.profiles[0]?"A · ":i===study.profiles[1]?"B · ":""}{r.subject||"Linha "+(i+1)} · {fmt(r.stop)} h · {r.values.join(" / ")}</option>)}</select></label>}
    <div className="version-pair">
      {study.features.map((f,i)=>{
        const update=(value:string)=>edit(values.map((v,j)=>i===j?value:v));
        return <label key={i}>{f.name} {f.unit}
          {f.kind==="numeric"?<input value={values[i]} inputMode="decimal" onChange={e=>update(e.target.value)}/>:
          <select value={values[i]} onChange={e=>update(e.target.value)}>{[...new Set(study.rows.map(r=>r.values[i]))].map(v=><option key={v}>{v}</option>)}</select>}
        </label>;
      })}
      {scenario.crow&&<label>{study.model==="pwp_gap"?"Desde a última falha":"Idade operacional"} (h)
        <input type="number" min="0" step="any" value={age} onChange={e=>clock(e.target.value)}/></label>}
      {pwp&&<label>Ordem da próxima falha<input type="number" min="1" value={order} onChange={e=>rank(e.target.value)}/></label>}
      <label>Missão do RBD (h)<input type="number" step="any" min="0" value={mission} onChange={e=>time(e.target.value)}/></label>
    </div>
    {error&&<p role="alert">{error}</p>}
    <button type="button" onClick={apply}>{busy?"Calculando…":"Aplicar perfil e calcular RBD"}</button>
  </fieldset>;
}

export function ScenarioPanel({bindings,report,remove,busy}:{bindings:Binding[];report:ConditionalResult|null;
  remove:(name?:string)=>void;busy:boolean}){
  const {basis,setBasis}=useResultsStore();
  const av=report?.availability!=null&&basis==="availability";
  const key=av?"availability":"R";
  const imp=av?"availability_importance":"reliability_importance";
  return <section className="operating-panel">
    <strong>Cenário operacional · {bindings.length} {bindings.length===1?"perfil":"perfis"}</strong>
    <small>Temporário · apenas Calcular usa estes perfis. Outras análises usam o cadastro original.</small>
    {bindings.map(b=><div key={b.block} className="operating-item">
      <button type="button" disabled={busy} onClick={()=>remove(b.block)}>Remover</button>
      <b>{b.block} · {names[b.study.model]}</b>
      <small>{b.study.features.map((f,i)=>f.name+" "+b.values[i]+" "+f.unit).join(" · ")}</small>
      {b.study.age!=null&&<small>{b.study.model==="pwp_gap"?"Tempo desde a falha":"Idade"} {fmt(b.age)} h {b.study.model.startsWith("pwp")&&" · falha "+b.order}</small>}
      {report?.profiles[b.block]?.expected!=null&&<small>{fmt(report.profiles[b.block].expected!)} falhas esperadas</small>}
      {report?.profiles[b.block]?.intensity!=null&&<small>Intensidade inicial · {fmt(report.profiles[b.block].intensity!)} falhas/h</small>}
      {report?.profiles[b.block]?.warnings.map(w=><small key={w}>{w}</small>)}
    </div>)}
    {report?<><p>Missão · {fmt(report.t)} h</p>
      <table><thead><tr><th>Sistema</th><th>Original</th><th>Cenário</th></tr></thead>
        <tbody><tr><th>R</th><td>{pct(report.original.R)}</td><td>{pct(report.R)}</td></tr>
          <tr><th>A estimada</th><td>{pct(report.original.availability)}</td><td>{pct(report.availability)}</td></tr></tbody></table>
      <label>Base do diagrama<select value={key} onChange={e=>setBasis(e.target.value==="R"?"reliability":"availability")}>
        <option value="R">Confiabilidade</option>
        {report.availability!=null&&<option value="availability">Disponibilidade estimada</option>}
      </select></label>
      <details open><summary>Impacto por bloco · original → cenário</summary>
        {Object.entries(report.components).map(([name,v])=>{
          const old=report.original.components[name];
          return <div className="operating-item" key={name}>
            <b>{name}</b> · {pct(old[key])} → {pct(v[key])}
            <small>Birnbaum {fmt(old[imp]!.birnbaum)} → {fmt(v[imp]!.birnbaum)} · Criticidade {fmt(old[imp]!.criticality)} → {fmt(v[imp]!.criticality)}</small>
          </div>;
        })}</details>
    </>:<p>Calcule para atualizar o cenário.</p>}
    <button type="button" disabled={busy} onClick={()=>remove()}>Voltar ao cálculo original</button>
  </section>;
}
