import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, getErrorMessage } from "../../api/client";
import "./bco.css";

const fields = ["age", "beta", "eta", "overhaul", "q", "replacement"] as const;
const labels = ["Idade (h)", "Forma β", "Escala η (h)", "Revisão (R$)", "q (0–1)", "Troca (R$)"];
type Row = Record<typeof fields[number], string>;
type Source = {name:string; cp:number|null; cf:number|null; q:number; model:string;
  params:Record<string,number>; error?:string; ad_warn?:boolean; ad_p?:number|null; ad_reason?:string|null};
const models:Record<string,string>={weibull:"Weibull",normal:"Normal",lognormal:"Lognormal",exponential:"Exponencial"};
const symbols:Record<string,string>={beta:"β",eta:"η (h)",lambda_:"λ",mu:"μ",sigma:"σ",mu_ln:"μ ln",sigma_ln:"σ ln"};
type Result = {
  inputs?:Source[];
  method: "infeasible" | "baseline" | "bco" | "exact";
  initial: number; maximum: number; achieved?: number; cost?: number;
  combinations: string; bco_cost?: number; bco_reliability?: number; seed: number;
  plan: {name: string; action: string; before: number; after: number; cost: number}[];
};
const money = (v: number) => v.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const pct = (v: number) => v.toLocaleString("pt-BR",{style:"percent",minimumFractionDigits:3});
const methods = {infeasible:"Meta inviável", baseline:"Meta já atendida", bco:"BCO · estimativa heurística", exact:"Mínimo confirmado por enumeração"};
type Props = {system:string; names:string[]; hours:number; save:()=>Promise<void>; close:()=>void};

export function BcoDialog({system,names,hours,save,close}:Props) {
  const modal = useRef<HTMLDialogElement>(null);
  const [rows,setRows] = useState<Record<string,Row>>({});
  const [goal,setGoal] = useState("98");
  const [missionHours,setMissionHours] = useState(String(hours));
  const [evaluatedHours,setEvaluatedHours] = useState(hours);
  const [result,setResult] = useState<Result>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  useEffect(()=>{const el=modal.current!; el.showModal(); return ()=>el.close();},[]);
  const [manual,setManual]=useState(false);
  const [sources,setSources]=useState<Source[]>();
  const [loadError,setLoadError]=useState("");
  const url="/systems/"+encodeURIComponent(system)+"/bco";
  useEffect(()=>{
    let active=true;
    api.get<Source[]>(url+"/inputs").then(({data})=>{
      if(active)setSources(data);
    }).catch(e=>{if(active)setLoadError(getErrorMessage(e));});
    return ()=>{active=false;};
  },[url]);
  const byName=new Map(sources?.map(s=>[s.name,s]));
  const blocked=names.some(n=>!byName.has(n)||byName.get(n)?.error);
  function payload(){
    return {hours:Number(missionHours),target:Number(goal)/100,...(manual?{components:components()}:
      {ages:Object.fromEntries(names.map(n=>[n,rows[n]?.age?Number(rows[n].age):null]))})};
  }
  function components(){
    return names.map(name=>({name,...Object.fromEntries(fields.map(key=>{
      const v=rows[name]?.[key];
      return [key,v ? Number(v) : null];
    }))}));
  }
  async function submit(event:FormEvent) {
    event.preventDefault();
    setBusy(true); setError(""); setResult(undefined);
    try {
      await save();
      const response = await api.post<Result>(url,payload());
      if(response.data.inputs)setSources(response.data.inputs);
      setEvaluatedHours(Number(missionHours));
      setResult(response.data);
    } catch(e) { setError(getErrorMessage(e)); }
    finally { setBusy(false); }
  }
  function download() {
    const a=document.createElement("a");
    const data={system,...payload(),inputs:manual?undefined:sources,result};
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    a.download="BCO-"+system+".json"; a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  async function read(file:File) {
    try {
      const data=JSON.parse(await file.text());
      if(!Number.isFinite(data.hours) || data.hours<=0 || data.hours>1e12) throw Error();
      if(data.ages && data.target>0 && data.target<=1 && names.every(n=>Object.prototype.hasOwnProperty.call(data.ages,n))){
        setManual(false);
        setRows(Object.fromEntries(names.map(n=>[n,{age:String(data.ages[n]??"")} as Row])));
        setGoal(String(Number((data.target*100).toFixed(8))));
        setMissionHours(String(data.hours));
        setResult(undefined); setError("");
        return;
      }
      if (!Array.isArray(data.components) || data.components.length!==names.length ||
          !names.every(name=>data.components.some((c:{name:string})=>c.name===name)) ||
          !(data.target>0 && data.target<=1)) throw Error();
      const next=Object.fromEntries(data.components.map((c:Record<string,unknown>)=>[c.name,
        Object.fromEntries(fields.map(k=>[k,c[k]==null?"":String(c[k])]))]));
      setManual(true); setRows(next); setGoal(String(Number((data.target*100).toFixed(8)))); setMissionHours(String(data.hours)); setResult(undefined);
      setError("");
    } catch { setError("Confira o formato do cenário e se as TAGs coincidem com o RBD."); }
  }
  return <dialog className="bco-dialog" ref={modal} aria-label="Alocação BCO"
    onCancel={e=>{e.preventDefault(); if(!busy)close();}}>
    <header><div><small>{system} · cenário de parada</small>
      <h2>Alocação de confiabilidade · BCO</h2></div>
      <button disabled={busy} onClick={close}>Fechar</button></header>
    <p>{manual?"Simulação manual independente do cadastro. A revisão conserva a fração q da idade e a troca zera a idade.":
      "Ajuste dos TTFs e suspensões dos blocos. Informe a idade virtual atual. A preventiva custa Cp e conserva a fração q da idade (0 renova). Sem Cp, só é possível manter. Cf é o custo de falha, apenas para consulta."}</p>
    <form onSubmit={submit} onChange={()=>setResult(undefined)}>
      <fieldset disabled={busy}>
        <div className="bco-line"><label>Missão (h) <input required value={missionHours} type="number" min="0.001" max="1000000000000" step="any" onChange={e=>setMissionHours(e.target.value)}/></label>
        <label>Meta (%) <input required value={goal} type="number" min="0.000001" max="100" step="any" onChange={e=>setGoal(e.target.value)}/></label>
        <label><input type="checkbox" checked={manual} onChange={e=>{setManual(e.target.checked);setError("");}}/> Simulação manual</label>
        <label>Abrir cenário <input type="file" accept=".json" onChange={e=>{const f=e.target.files?.[0];if(f)void read(f);e.target.value="";}}/></label></div>
        {!manual ? (loadError?<p role="alert">{loadError}</p>:!sources?<p>Ajustando distribuições…</p>:
          <div className="bco-grid"><table><thead><tr><th>Ativo</th><th>Distribuição do bloco</th><th>Cp</th><th>Cf</th><th>q</th><th>Idade (h)</th></tr></thead>
          <tbody>{names.map(name=>{
            const b=byName.get(name);
            return <tr key={name}><th>{name}</th><td>{!b?"Bloco não encontrado":b.error||<>
              {models[b.model]} · {Object.entries(b.params).map(([k,v])=>symbols[k]+" = "+v.toLocaleString("pt-BR",{maximumSignificantDigits:6})).join(" · ")}
              {b.ad_reason ? " · AD* inconclusivo · "+b.ad_reason :
                b.ad_p!=null && (" · AD* p = "+b.ad_p.toFixed(4)+(b.ad_warn?" · Rejeitado a 5%":" · Sem rejeição a 5%"))}</>}</td>
              <td>{b?.cp==null?"Sem Cp":money(b.cp)}</td><td>{b?.cf==null?"—":money(b.cf)}</td><td>{b?.q}</td>
              <td><input type="number" required min={0} max={1e12} step="any" aria-label={name+" Idade (h)"}
                value={rows[name]?.age??""} onChange={e=>setRows({...rows,[name]:{...rows[name],age:e.target.value}})}/></td></tr>;
          })}</tbody></table></div>) :
        <div className="bco-grid"><table><thead><tr><th>Ativo</th>{labels.map(l=><th key={l}>{l}</th>)}</tr></thead>
        <tbody>{names.map(name=><tr key={name}><th>{name}</th>{fields.map((k,i)=>
          <td key={k}><input type="number" aria-label={name+" "+labels[i]} value={rows[name]?.[k]??""}
            required={i<3 || (k==="q" && !!rows[name]?.overhaul)} min={i===1||i===2?1e-12:0}
            max={k==="q"?1:k==="beta"?100:undefined} step={k==="replacement"||k==="overhaul"?0.01:"any"}
            onChange={e=>setRows({...rows,[name]:{...rows[name],[k]:e.target.value}})}/></td>)}</tr>)}</tbody></table></div>}
        <div className="bco-line"><button type="submit" disabled={!names.length||(!manual&&blocked)}>{busy?"Calculando…":"Salvar RBD e otimizar"}</button>
        <button type="button" onClick={download}>Exportar cenário JSON</button></div>
      </fieldset>
    </form>
    {error&&<p role="alert">{error}</p>}
    {result&&<section aria-live="polite">
      <h3>{methods[result.method]}</h3>
      <p>Missão {evaluatedHours.toLocaleString("pt-BR")} h · meta {goal}% · atual {pct(result.initial)} · máxima {pct(result.maximum)} · {BigInt(result.combinations).toLocaleString("pt-BR")} planos</p>
      {result.method==="infeasible"&&<p className="bco-feasibility-note">Mesmo com todas as intervenções disponíveis, a confiabilidade máxima fica abaixo da meta nessa missão. {result.maximum===0?"O valor é tão pequeno que aparece como zero na precisão do cálculo. ":""}Tente uma missão mais curta ou revise os TTFs, ajustes e custos dos ativos.</p>}
      {result.cost!=null&&result.achieved!=null&&<>
        <h2>{money(result.cost)} · {pct(result.achieved)}</h2>
        {result.bco_cost!=null&&<p>BCO com semente {result.seed} · {money(result.bco_cost)} · {pct(result.bco_reliability!)}</p>}
        <div className="bco-grid"><table><thead><tr><th>Ativo</th><th>Ação</th><th>Antes</th><th>Depois</th><th>Custo</th></tr></thead>
        <tbody>{result.plan.map(r=><tr key={r.name}><th>{r.name}</th><td>{r.action}</td><td>{pct(r.before)}</td><td>{pct(r.after)}</td><td>{money(r.cost)}</td></tr>)}</tbody></table></div>
      </>}
    </section>}
    <p>Exporte para preservar as premissas antes de fechar. A análise não altera o cadastro dos ativos.</p>
  </dialog>;
}
