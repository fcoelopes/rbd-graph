import {Recurrent} from "./Recurrent";
import {Survival} from "./Survival";
import {Timeline} from "./Timeline";
import {useEffect,useRef,useState} from "react";
import {api,getErrorMessage} from "../../api/client";
import {comparison,type Version} from "./comparison";
import "./versions.css";

function title(row:Version){
  const date=new Date(row.created.replace(/\[.*\]$/,"").replace(/(\.\d{3})\d+/,"$1"));
  return [row.baseline,date.toLocaleString("pt-BR"),row.t+" h",row.id.slice(0,8)].filter(Boolean).join(" · ");
}
function format(value:number|null,percent=false,delta=false){
  if(value==null)return "—";
  const n=value*(percent?100:1);
  return (delta&&n>0?"+":"")+n.toLocaleString("pt-BR",{maximumSignificantDigits:6})+(percent?(delta?" p.p.":"%"):"");
}
export function VersionsDialog({system,block,onClose}:{system:string;block:string;onClose:()=>void}){
  const ref=useRef<HTMLDialogElement>(null);
  const [view,toggle]=useState("comparison");
  const [rows,setRows]=useState<Version[]>([]);
  const [base,reference]=useState("");
  const [target,select]=useState("");
  const [label,name]=useState("");
  const [busy,wait]=useState(true);
  const [message,show]=useState("");
  const [error,fail]=useState("");
  const url="/systems/"+encodeURIComponent(system)+"/blocks/"+encodeURIComponent(block)+"/versions";
  useEffect(()=>{
    const dialog=ref.current!;
    dialog.showModal();
    let live=true;
    api.get<Version[]>(url).then(({data})=>{
      if(!live)return;
      setRows(data);select(data[0]?.id??"");
      reference((data.find((v,i)=>i>0&&v.baseline)||data[1]||data[0])?.id??"");
    }).catch(e=>{if(live)fail(getErrorMessage(e))}).finally(()=>{if(live)wait(false)});
    return ()=>{live=false;dialog.close()};
  },[url]);
  const a=rows.find(v=>v.id===base),b=rows.find(v=>v.id===target);
  function clear(){show("");fail("");name("")}
  async function action(kind:"baseline"|"replay"|"download"){
    const id=kind==="baseline"?base:target;
    const path=url+"/"+id;
    wait(true);show("");fail("");
    try{
      if(kind==="baseline"){
        const {data}=await api.post(path+"/baseline",{name:label.trim()});
        setRows(old=>old.map(v=>v.id===id?{...v,baseline:data.baseline}:v));
        show("Baseline salva na versão de referência.");name("");
      }else if(kind==="replay"){
        const {data}=await api.post(path+"/replay");
        show((data.matches?"Resultados reproduzidos dentro da tolerância.":"O recálculo divergiu do resultado salvo.")+
          (data.same_runtime?"":" A versão do motor ou das dependências mudou.")+" O bloco atual foi preservado.");
      }else{
        const {data}=await api.get(path);
        const link=document.createElement("a");
        link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
        link.download="snapshot-"+id+".json";link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      }
    }catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  const metrics=a&&b?comparison(a,b):[];
  return <dialog ref={ref} className="versions" onCancel={onClose} aria-label="Histórico e versões">
    <header><div><small>{block} · {rows.length} versões</small><h2>Histórico e versões</h2></div>
      <button onClick={onClose}>Fechar</button></header>
    {error&&<p role="alert">{error}</p>}
    {message&&<p role="status">{message}</p>}
    {busy&&<p>Processando…</p>}
    {!busy&&!error&&!rows.length&&<p>Calcule o sistema para registrar a primeira versão. Os resultados antigos continuam no histórico, sem dados suficientes para reprodução.</p>}
    {a&&b&&<fieldset disabled={busy}>
      <nav aria-label="Visualização do histórico">
        <button aria-pressed={view==="comparison"} onClick={()=>{clear();toggle("comparison")}}>Comparação</button>
        <button aria-pressed={view==="timeline"} onClick={()=>{clear();toggle("timeline")}}>Linha do tempo e BOCPD</button>
        <button aria-pressed={view==="survival"} onClick={()=>{clear();toggle("survival")}}>Regressão de sobrevivência</button>
        <button aria-pressed={view==="recurrent"} onClick={()=>{clear();toggle("recurrent")}}>Eventos recorrentes</button>
      </nav>
      {view!=="comparison"?<><label>Versão analisada<select value={target} onChange={e=>select(e.target.value)}>
        {rows.map(r=><option key={r.id} value={r.id}>{title(r)}</option>)}</select></label>
        {view==="recurrent"?<Recurrent onClose={onClose} key={target} url={url+"/"+target}/>:view==="timeline"?<Timeline key={target} url={url+"/"+target}/>:<Survival onClose={onClose} key={target} url={url+"/"+target}/>}</>:<>
      <div className="version-pair">
        <label>Referência<select value={base} onChange={e=>{clear();reference(e.target.value)}}>
          {rows.map(r=><option key={r.id} value={r.id}>{title(r)}</option>)}</select></label>
        <label>Comparar com<select value={target} onChange={e=>{clear();select(e.target.value)}}>
          {rows.map(r=><option key={r.id} value={r.id}>{title(r)}</option>)}</select></label>
      </div>
      {a.baseline?<p>Baseline de referência · <strong>{a.baseline}</strong></p>:
        <form onSubmit={e=>{e.preventDefault();void action("baseline")}}>
          <input aria-label="Nome da baseline" maxLength={100} required value={label} placeholder="Ex. Antes da revisão geral" onChange={e=>name(e.target.value)}/>
          <button disabled={!label.trim()}>Fixar referência como baseline</button>
        </form>}
      {base===target&&<p>Mesma versão selecionada. Escolha outra versão para avaliar mudanças.</p>}
      {metrics.some(m=>m.mismatch)&&<p className="versions-note">Missão, percentil Bx, modelo, β ou cenário diferente. Omitimos as diferenças que dependem dessas condições.</p>}
      <div className="version-table"><table>
        <thead><tr><th>Indicador</th><th>Referência</th><th>Comparação</th><th>Diferença</th></tr></thead>
        <tbody>
          <tr><th>Modelo</th><td>{a.distribution}</td><td>{b.distribution}</td><td>—</td></tr>
          {(a.scenario||b.scenario)&&<tr><th>Cenário</th><td>{a.scenario}</td><td>{b.scenario}</td><td>—</td></tr>}
          {a.bx!==b.bx&&<tr><th>Percentil Bx</th><td>{a.bx}</td><td>{b.bx}</td><td>—</td></tr>}
          {metrics.map(m=><tr key={m.key}><th>{m.label}</th><td>{format(m.x,m.percent)}</td>
            <td>{format(m.y,m.percent)}</td><td>{base===target?"—":format(m.delta,m.percent,true)}</td></tr>)}
        </tbody></table></div>
      <p>Versão de comparação · {b.id.slice(0,8)}. A reprodução usa o sistema salvo e o motor instalado.</p>
      <footer><button onClick={()=>action("replay")}>Reproduzir cálculo</button>
        <button onClick={()=>action("download")}>Exportar sistema e resultados (JSON)</button></footer>
      </> }
    </fieldset>}
  </dialog>;
}
