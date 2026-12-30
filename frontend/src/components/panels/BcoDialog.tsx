import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, getErrorMessage } from "../../api/client";
import "./bco.css";

const fields = ["age", "beta", "eta", "overhaul", "q", "replacement"] as const;
const labels = ["Idade (h)", "Forma β", "Escala η (h)", "Revisão (R$)", "q (0–1)", "Troca (R$)"];
type Row = Record<typeof fields[number], string>;
type Result = {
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
  const [result,setResult] = useState<Result>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  useEffect(()=>{const el=modal.current!; el.showModal(); return ()=>el.close();},[]);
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
      const response = await api.post<Result>("/systems/"+encodeURIComponent(system)+"/bco",{
        hours,target:Number(goal)/100,components:components()
      });
      setResult(response.data);
    } catch(e) { setError(getErrorMessage(e)); }
    finally { setBusy(false); }
  }
  function download() {
    const a=document.createElement("a");
    const data={system,hours,target:Number(goal)/100,components:components(),result};
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    a.download="BCO-"+system+".json"; a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  async function read(file:File) {
    try {
      const data=JSON.parse(await file.text());
      if (!Array.isArray(data.components) || data.components.length!==names.length ||
          !names.every(name=>data.components.some((c:{name:string})=>c.name===name)) ||
          !(data.target>0 && data.target<=1)) throw Error();
      const next=Object.fromEntries(data.components.map((c:Record<string,unknown>)=>[c.name,
        Object.fromEntries(fields.map(k=>[k,c[k]==null?"":String(c[k])]))]));
      setRows(next); setGoal(String(Number((data.target*100).toFixed(8)))); setResult(undefined);
      setError(data.hours===hours?"":"Será usada a missão do editor, em horas.");
    } catch { setError("Confira o formato do cenário e se as TAGs coincidem com o RBD."); }
  }
  return <dialog className="bco-dialog" ref={modal} aria-label="Alocação BCO"
    onCancel={e=>{e.preventDefault(); if(!busy)close();}}>
    <header><div><small>{system} · {hours.toLocaleString("pt-BR")} h</small>
      <h2>Alocação de confiabilidade · BCO</h2></div>
      <button disabled={busy} onClick={close}>Fechar</button></header>
    <p>Informe a Weibull de cada ativo para uma missão sem reparos. Os parâmetros são do cenário e independem do ajuste de TTF. A revisão conserva a fração q da idade. A troca zera a idade. Deixe o custo em branco para excluir uma ação.</p>
    <form onSubmit={submit} onChange={()=>setResult(undefined)}>
      <fieldset disabled={busy}>
        <div className="bco-line"><label>Meta (%) <input required value={goal} type="number" min="0.000001" max="100" step="any" onChange={e=>setGoal(e.target.value)}/></label>
        <label>Abrir cenário <input type="file" accept=".json" onChange={e=>{const f=e.target.files?.[0];if(f)void read(f);e.target.value="";}}/></label></div>
        <div className="bco-grid"><table><thead><tr><th>Ativo</th>{labels.map(l=><th key={l}>{l}</th>)}</tr></thead>
        <tbody>{names.map(name=><tr key={name}><th>{name}</th>{fields.map((k,i)=>
          <td key={k}><input type="number" aria-label={name+" "+labels[i]} value={rows[name]?.[k]??""}
            required={i<3 || (k==="q" && !!rows[name]?.overhaul)} min={i===1||i===2?1e-12:0}
            max={k==="q"?1:k==="beta"?100:undefined} step={k==="replacement"||k==="overhaul"?0.01:"any"}
            onChange={e=>setRows({...rows,[name]:{...rows[name],[k]:e.target.value}})}/></td>)}</tr>)}</tbody></table></div>
        <div className="bco-line"><button type="submit" disabled={!names.length}>{busy?"Calculando…":"Salvar RBD e otimizar"}</button>
        <button type="button" onClick={download}>Exportar cenário JSON</button></div>
      </fieldset>
    </form>
    {error&&<p role="alert">{error}</p>}
    {result&&<section aria-live="polite">
      <h3>{methods[result.method]}</h3>
      <p>Atual {pct(result.initial)} · Máxima {pct(result.maximum)} · {BigInt(result.combinations).toLocaleString("pt-BR")} planos</p>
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
