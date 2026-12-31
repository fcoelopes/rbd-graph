import { useState, type FormEvent } from "react";
import { api, getErrorMessage } from "../../api/client";
import "./improvements.css";

const families = {
  exponential: {label:"Exponencial", fields:{lambda_:"λ (1/h)"}},
  weibull: {label:"Weibull", fields:{beta:"Forma β", eta:"Escala η (h)"}},
  lognormal: {label:"Lognormal", fields:{mu_ln:"μ ln(h)", sigma_ln:"σ ln(h)"}},
  normal: {label:"Normal", fields:{mu:"Média (h)", sigma:"Desvio (h)"}},
};
type Model = keyof typeof families;
type Option = {id?:string; name:string; ci:number; model:Model; params:Record<string,number>};
export type Catalog = {revision?:number; ci_scale?:number|null; alternatives?:Option[]};
type Block = {name:string; catalog?:Catalog; model?:string; params?:Record<string,number>;
  error?:string; predictions?:Record<string,number>};
type Props = {system:string; blocks:Block[]; busy:boolean; dirty:boolean;
  change:(dirty:boolean)=>void; saving:(value:boolean)=>void;
  saved:(name:string,catalog:Catalog)=>void};

export function ImprovementCatalog({system,blocks,busy,dirty,change,saving,saved}:Props) {
  const [tag,setTag]=useState(blocks[0].name);
  const block=blocks.find(b=>b.name===tag)??blocks[0];
  const [draft,setDraft]=useState<Catalog>(block.catalog??{});
  const [message,setMessage]=useState("");
  const options=draft.alternatives??[];
  function update(next:Option[]){
    setDraft({...draft,alternatives:next});change(true);setMessage("");
  }
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const data=new FormData(event.currentTarget);
    const alternatives=options.map((a,i)=>({
      name:String(data.get("name"+i)).trim(), ci:Number(data.get("ci"+i)), model:a.model,
      params:Object.fromEntries(Object.keys(families[a.model].fields).map(k=>[k,Number(data.get(k+i))]))
    }));
    const names=alternatives.map(a=>a.name.toLowerCase());
    if(new Set(names).size!==names.length || names.includes("manter") || names.includes("")){
      setMessage("Use nomes únicos e diferentes de Manter.");return;
    }
    saving(true);
    try {
      const {data:catalog}=await api.put<Catalog>("/systems/"+encodeURIComponent(system)+"/blocks/"+
        encodeURIComponent(block.name)+"/improvements", {revision:draft.revision??0,
        ci_scale:data.get("scale")?Number(data.get("scale")):null,alternatives});
      setDraft(catalog);saved(block.name,catalog);change(false);setMessage("Cadastro salvo em "+block.name+".");
    } catch(e){setMessage(getErrorMessage(e));} finally {saving(false);}
  }
  const [reset,setReset]=useState(0);
  function select(b:Block){
    setTag(b.name);setDraft(b.catalog??{});change(false);setMessage("");setReset(reset+1);
  }
  return <form className="ci-editor" onSubmit={submit} onChange={e=>{
    if((e.target as HTMLInputElement).name!=="block"){change(true);setMessage("");}
  }}>
    <fieldset disabled={busy} key={tag+"-"+reset}>
      <div className="bco-line">
        <label>Bloco <select name="block" disabled={dirty} value={block.name}
          onChange={e=>select(blocks.find(b=>b.name===e.target.value)!)}>
          {blocks.map(b=><option key={b.name} value={b.name}>{b.name} ({b.catalog?.alternatives?.length??0})</option>)}
        </select></label>
        <label>Escala da curva contínua (R$, opcional) <input type="number" name="scale"
          min=".01" step=".01" max="10000000000" defaultValue={draft.ci_scale??""}/></label>
        <button type="button" disabled={options.length>=50} onClick={()=>update([...options,
          {id:crypto.randomUUID(),name:"",ci:NaN,model:"weibull",params:{}}])}>+ Alternativa</button>
      </div>
      <p>{block.error??"Manter · R$ 0 · "+block.model+" · "+Object.entries(block.params??{}).map(([k,v])=>k+" = "+v.toPrecision(5)).join(" · ")}</p>
      {options.map((a,i)=><div className="ci-option" key={a.id??"saved-"+a.name}>
        <label>Proposta <input required name={"name"+i} maxLength={100} defaultValue={a.name}
          /></label>
        <label>Ci (R$) <input required type="number" min="0" max="10000000000" step=".01"
          name={"ci"+i} defaultValue={Number.isFinite(a.ci)?a.ci:""}/></label>
        <label>Distribuição <select value={a.model} onChange={e=>update(options.map((o,j)=>i===j?
          {...o,model:e.target.value as Model,params:{}}:o))}>
          {Object.entries(families).map(([key,m])=><option key={key} value={key}>{m.label}</option>)}
        </select></label>
        {Object.entries(families[a.model].fields).map(([k,label])=><label key={k}>{label}
          <input type="number" required step="any" min={k==="mu_ln"?undefined:1e-300}
            name={k+i} defaultValue={a.params[k]??""}/></label>)}
        {!dirty&&block.predictions?.[a.name]!=null&&<strong>R {(100*block.predictions[a.name]).toFixed(4)}%</strong>}
        <button type="button" onClick={()=>update(options.filter((_,j)=>j!==i))}>Remover</button>
      </div>)}
      {dirty&&<div className="bco-line"><button type="submit">Salvar propostas de {block.name}</button>
        <button type="button" onClick={()=>select(block)}>Descartar edição</button></div>}
      {message&&<p role="status">{message}</p>}
    </fieldset>
  </form>;
}
