import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, getErrorMessage } from "../../api/client";
import "./bco.css";
import {ImprovementCatalog,type Catalog} from "./ImprovementCatalog";

const fields = ["age", "beta", "eta", "overhaul", "q", "replacement"] as const;
const labels = ["Idade (h)", "Forma β", "Escala η (h)", "Revisão (R$)", "q (0–1)", "Troca (R$)"];
type Row = Record<typeof fields[number], string>;
const objectives = {
  reliability:"Confiabilidade sem restauração",
  availability:"Disponibilidade ao fim da missão",
  availability_mean:"Disponibilidade média na missão",
  continuity:"Missão sem interrupção sistêmica",
};
type Objective = keyof typeof objectives;
type Source = {age?:number;catalog?:Catalog; predictions?:Record<string,number>; feasibility:number|null; r_max:number|null; name:string; cp:number|null; cf:number|null; q:number; model:string;
  params:Record<string,number>; error?:string; ad_warn?:boolean; ad_p?:number|null; ad_reason?:string|null};
const models:Record<string,string>={crow:"Crow-AMSAA",weibull:"Weibull",normal:"Normal",lognormal:"Lognormal",exponential:"Exponencial"};
const symbols:Record<string,string>={beta:"β",eta:"η (h)",lambda_:"λ",mu:"μ",sigma:"σ",mu_ln:"μ ln",sigma_ln:"σ ln"};
type Result = {
  inputs?:Source[];
  interval?: number[]; estimate?: number; simulations?:number; evaluated?:number; validated?:number;
  method: "ram" | "unconfirmed" | "infeasible" | "baseline" | "bco" | "exact" | "continuous";
  initial: number; maximum: number; achieved?: number; cost?: number;
  combinations?: string; bco_cost?: number; bco_reliability?: number; seed: number;
  plan: {name: string; action: string; before: number; after: number; cost: number}[];
};
const money = (v: number) => v.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const pct = (v: number) => v.toLocaleString("pt-BR",{style:"percent",minimumFractionDigits:3});
const methods = {ram:"Menor custo entre os planos confirmados",unconfirmed:"Meta não confirmada nos planos avaliados",continuous:"BCO contínuo · estimativa heurística",infeasible:"Meta inviável", baseline:"Meta já atendida", bco:"BCO · estimativa heurística", exact:"Mínimo confirmado por enumeração"};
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
  const [mode,setMode]=useState("maintenance");
  const [scale,setScale]=useState("relative");
  const portfolio=mode==="portfolio";
  const [dirty,setDirty]=useState(false);
  const [saving,setSaving]=useState(false);
  const dismiss=()=>{if(!busy&&!saving&&(!dirty||window.confirm("Descartar as alterações nas propostas?")))close();};
  const manual=mode==="manual";
  const continuous=mode==="continuous";
  const [objective,setObjective]=useState<Objective>("reliability");
  const selectable=!manual&&!continuous;
  const price=(v:number)=>continuous&&scale==="relative"
    ? v.toLocaleString("pt-BR",{maximumSignificantDigits:6})+" u.c." : money(v);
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
  const age=(n:string)=>rows[n]?.age??byName.get(n)?.age?.toString()??"";
  function payload(){
    const duration=Number(missionHours);
    if(portfolio)return {mode,objective,hours:duration,target:Number(goal)/100,revisions:Object.fromEntries(names.map(n=>[n,byName.get(n)?.catalog?.revision??0]))};
    if(continuous)return {mode,scale,hours:duration,target:Number(goal)/100};
    return {hours:duration,target:Number(goal)/100,...(manual?{components:components()}:
      {objective,ages:Object.fromEntries(names.map(n=>[n,age(n)?Number(age(n)):null]))})};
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
      const metric=data.objective??"reliability";
      if(typeof metric!=="string"||!Object.prototype.hasOwnProperty.call(objectives,metric))throw Error();
      if(!Number.isFinite(data.hours) || data.hours<=0 || data.hours>1e12) throw Error();
      if((data.mode==="continuous"||data.mode==="portfolio") && data.target>0 && data.target<=1 &&
          Array.isArray(data.inputs) && data.inputs.length===names.length &&
          names.every(n=>data.inputs.some((b:Source)=>b.name===n))){
        setObjective(metric as Objective);setMode(data.mode);setScale(data.scale==="ci"?"ci":"relative");
        setGoal(String(Number((data.target*100).toFixed(8))));
        setMissionHours(String(data.hours));
        setResult(undefined);setError(data.scale==="cp"?"Escala antiga com Cp retirada. Usando unidades relativas.":data.mode==="portfolio"?"Serão usadas as propostas salvas atualmente nos blocos.":"");return;
      }
      if(data.ages && data.target>0 && data.target<=1 && names.every(n=>Object.prototype.hasOwnProperty.call(data.ages,n))){
        setObjective(metric as Objective);setMode("maintenance");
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
      setMode("manual"); setRows(next); setGoal(String(Number((data.target*100).toFixed(8)))); setMissionHours(String(data.hours)); setResult(undefined);
      setError("");
    } catch { setError("Confira o formato do cenário e se as TAGs coincidem com o RBD."); }
  }
  return <dialog className="bco-dialog" ref={modal} aria-label="Alocação BCO"
    onCancel={e=>{e.preventDefault(); dismiss();}}>
    <header><div><small>{system} · cenário de parada</small>
      <h2>Otimização da missão · BCO</h2></div>
      <button disabled={busy||saving} onClick={dismiss}>Fechar</button></header>
    <p>{portfolio?"Cadastre propostas por bloco. O BCO escolhe no máximo uma por ativo, ou mantém o projeto por R$ 0. Informe o custo total de melhoria (Ci) e a distribuição após a intervenção, com tempos em horas. Propostas começam na idade zero e mantêm a política de reparo. Crow-AMSAA mantido parte da exposição acumulada.":continuous?"Melhoria de engenharia a partir da referência do bloco. Quanto maior a Feasibility, menor o custo para o mesmo ganho. R Max limita a meta de cada ativo. A análise não inclui o custo de restaurar os ativos." : manual?"Simulação manual independente do cadastro. A revisão conserva a fração q da idade e a troca zera a idade.":
      "Ajuste dos TTFs e suspensões dos blocos. Informe a idade virtual atual. A preventiva custa Cp e conserva a fração q da idade (0 renova). Sem Cp, só é possível manter. Cf é o custo de falha, apenas para consulta."}</p>
    {portfolio&&sources&&sources.length>0&&<ImprovementCatalog system={system} blocks={sources}
      busy={busy||saving} dirty={dirty} saving={setSaving}
      change={d=>{setDirty(d);setResult(undefined);}}
      saved={(name,catalog)=>{setSources(sources.map(b=>b.name===name?{...b,catalog,predictions:undefined}:b));setError("");}}/>}
    <form onSubmit={submit} onChange={()=>setResult(undefined)}>
      <fieldset disabled={busy||dirty||saving}>
        <div className="bco-line"><label>Missão (h) <input required value={missionHours} type="number" min="0.001" max="1000000000000" step="any" onChange={e=>setMissionHours(e.target.value)}/></label>
        <label>Meta (%) <input required value={goal} type="number" min="0.000001" max="100" step="any" onChange={e=>setGoal(e.target.value)}/></label>
        <label>Modalidade <select value={mode} onChange={e=>{setMode(e.target.value);setError("");}}>
          <option value="maintenance">Manutenção</option>
          <option value="portfolio">Alternativas de melhoria · Ci</option>
          <option value="continuous">BCO contínuo · Melhorias</option>
          <option value="manual">Simulação manual</option>
        </select></label>
        {selectable&&<label>Indicador da meta <select aria-label="Indicador da meta" value={objective} onChange={e=>setObjective(e.target.value as Objective)}>
          {Object.entries(objectives).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>}
        {continuous&&<label>Escala <select value={scale} onChange={e=>setScale(e.target.value)}>
          <option value="relative">Custo relativo (u.c.)</option>
          <option value="ci">Escala de melhoria (R$)</option>
        </select></label>}
        <label>Abrir cenário <input type="file" accept=".json" onChange={e=>{const f=e.target.files?.[0];if(f)void read(f);e.target.value="";}}/></label></div>
        {selectable&&objective!=="reliability"?<p>Reparos permitidos. O limite inferior do IC de 95% deve atingir a meta. {objective==="continuity"?"O sistema deve operar sem parar. Por ativo, a tabela mostra a probabilidade de nenhuma falha.":objective==="availability_mean"?"Mede a fração média do tempo em operação.":"Mede a chance de estar operando no instante final."}</p>:<p>Meta de confiabilidade sem restauração durante a missão.</p>}
        {continuous&&<p>{scale==="ci"?"Defina a escala da curva de cada bloco em Alternativas de melhoria. Ela é independente do Cp.":"Uma unidade de custo por ativo como escala. Os resultados mostram o custo incremental em unidades relativas."}</p>}
        {!manual ? (loadError?<p role="alert">{loadError}</p>:!sources?<p>Ajustando distribuições…</p>:
          portfolio?<p>{sources.map(b=>b.name+" · "+(b.error??((b.catalog?.alternatives?.length??0)+" propostas"))).join("  |  ")}</p>:
          <div className="bco-grid"><table><thead><tr><th>Ativo</th><th>Distribuição do bloco</th><th>{continuous?"Escala":"Cp"}</th>{continuous?<><th>Feasibility</th><th>R Max</th></>:<><th>Cf</th><th>q</th><th>Idade (h)</th></>}</tr></thead>
          <tbody>{names.map(name=>{
            const b=byName.get(name);
            return <tr key={name}><th>{name}</th><td>{!b?"Bloco não encontrado":b.error||<>
              {models[b.model]} · {Object.entries(b.params).map(([k,v])=>symbols[k]+" = "+v.toLocaleString("pt-BR",{maximumSignificantDigits:6})).join(" · ")}
              {b.ad_reason ? " · AD* inconclusivo · "+b.ad_reason :
                b.ad_p!=null && (" · AD* p = "+b.ad_p.toFixed(4)+(b.ad_warn?" · Rejeitado a 5%":" · Sem rejeição a 5%"))}</>}</td>
              <td>{continuous?(b?.catalog?.ci_scale?money(b.catalog.ci_scale):"—"):b?.cp==null?"Sem Cp":money(b.cp)}</td>{continuous?<><td>{b?.feasibility??"Ausente"}</td><td>{b?.r_max==null?"Ausente":pct(b.r_max)}</td></>:<><td>{b?.cf==null?"—":money(b.cf)}</td><td>{b?.q}</td>
              <td><input type="number" required min={0} max={1e12} step="any" aria-label={name+" Idade (h)"}
                value={age(name)} onChange={e=>setRows({...rows,[name]:{...rows[name],age:e.target.value}})}/></td></>}</tr>;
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
      {result.interval?<p>{objectives[objective]} · {evaluatedHours} h · meta {goal}% · inicial {pct(result.initial)} · estimativa {pct(result.estimate!)} · IC 95% de {pct(result.interval[0])} a {pct(result.interval[1])} · {result.evaluated} de {result.combinations} planos avaliados · {result.validated} reavaliados com {result.simulations} trajetórias cada.</p>:continuous?<p>Missão {evaluatedHours.toLocaleString("pt-BR")} h · meta {goal}% · referência {pct(result.initial)} · limite teórico {pct(result.maximum)}</p>:
      <p>Missão {evaluatedHours.toLocaleString("pt-BR")} h · meta {goal}% · {portfolio?"referência":"atual"} {pct(result.initial)} · máxima {pct(result.maximum)} · {BigInt(result.combinations!).toLocaleString("pt-BR")} planos</p>}
      {result.method==="infeasible"&&<p className="bco-feasibility-note">{portfolio?"As propostas salvas não atingem a meta. Cadastre alternativas de maior confiabilidade.":continuous?"A meta supera o limite do sistema definido por R Max. Revise os limites dos ativos ou a arquitetura.":"Mesmo com todas as intervenções disponíveis, a confiabilidade máxima fica abaixo da meta nessa missão. Tente uma missão mais curta ou revise os TTFs, ajustes e custos dos ativos."} {result.maximum===0?"A confiabilidade é tão pequena que aparece como zero na precisão do cálculo.":""}</p>}
      {result.cost!=null&&result.achieved!=null&&<>
        <h2>{price(result.cost)} · {pct(result.achieved)}</h2>
        {result.bco_cost!=null&&<p>BCO com semente {result.seed} · {money(result.bco_cost)} · {pct(result.bco_reliability!)}</p>}
        <div className="bco-grid"><table><thead><tr><th>Ativo</th><th>Ação</th><th>{continuous?"Referência":"Antes"}</th><th>{continuous?"Meta do ativo":"Depois"}</th><th>Custo</th></tr></thead>
        <tbody>{result.plan.map(r=><tr key={r.name}><th>{r.name}</th><td>{r.action}</td><td>{pct(r.before)}</td><td>{pct(r.after)}</td><td>{price(r.cost)}</td></tr>)}</tbody></table></div>
      </>}
    </section>}
    {!portfolio&&<p>Exporte para preservar as premissas antes de fechar. A análise não altera o cadastro dos ativos.</p>}
  </dialog>;
}
