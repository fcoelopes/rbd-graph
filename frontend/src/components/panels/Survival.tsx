import {ApplyProfile,type StudyInput} from "./OperatingScenario";
import {useState,useEffect,type FormEvent} from "react";
import {api,getErrorMessage} from "../../api/client";
import {example,parseStudy,type Dataset,type Feature} from "./survivalData";
import "./survival.css";

type Result={
  model:string;units:number;failures:number;censored:number;references:string[];log_likelihood:number;
  effects:{name:string;coef:number;se:number;ratio:number;low:number;high:number;p:number}[];
  parameters:{shape?:number;sigma?:number;last_event?:number};
  survival:(number|null)[];warnings:string[];
};
const fmt=(value:number)=>value.toLocaleString("pt-BR",{maximumSignificantDigits:5});
function Results({result:r,mission}:{result:Result;mission:string}){
  const aft=r.model.endsWith("aft");
  const cox=r.model==="cox";
  const param=r.parameters;
  return <section className="sr-result" aria-live="polite">
    <h3>Confiabilidade prevista em {mission} h</h3>
    <div className="version-pair">{r.survival.map((v,i)=><div key={i}>
      Perfil {i?"B":"A"} <strong>{v==null?"—":fmt(v*100)+"%"}</strong>
      {v!=null&&<div className="sr-bar"><div style={{width:(100*v)+"%"}}/></div>}
    </div>)}</div>
    <p>{r.units} unidades · {r.failures} falhas · {r.censored} censuras · Log-verossimilhança {cox?"parcial":""} {fmt(r.log_likelihood)}</p>
    <p>{cox?"Empates de Efron · risco basal acumulado de Breslow · última falha em "+fmt(param.last_event!)+" h":param.shape?"Forma Weibull β = "+fmt(param.shape):"Desvio lognormal σ = "+fmt(param.sigma!)}</p>
    {r.references.length>0&&<p>Referência · {r.references.join(", ")}</p>}
    <div className="version-table"><table><thead><tr><th>Covariável</th><th>Coef.</th><th>EP</th><th>{aft?"TR":"HR"}</th><th>IC 95% da razão</th><th>p</th></tr></thead>
      <tbody>{r.effects.map((e,i)=><tr key={i}><th>{e.name}</th><td>{fmt(e.coef)}</td><td>{fmt(e.se)}</td>
        <td><strong>{fmt(e.ratio)}</strong></td><td>{fmt(e.low)} a {fmt(e.high)}</td><td>{fmt(e.p)}</td></tr>)}</tbody>
    </table></div>
    <p>{aft?"TR acima de 1 indica maior duração até a falha.":"HR acima de 1 indica maior risco instantâneo de falha. O modelo pressupõe riscos proporcionais."} Efeito por unidade ou em relação à categoria de referência, mantendo as demais condições constantes.</p>
    {r.warnings.map(w=><p className="versions-note" key={w}>{w}</p>)}
  </section>;
}

export function Survival({url,onClose}:{url:string;onClose:()=>void}){
  const [snapshot,setSnapshot]=useState<Dataset>();
  const [data,setData]=useState<Dataset>();
  const [manual,setManual]=useState(false);
  const [text,write]=useState("");
  const [pending,mark]=useState(false);
  const [selected,select]=useState<number[]>([]);
  const [model,setModel]=useState("cox");
  const [mission,setMission]=useState("");
  const [profiles,setProfiles]=useState([0,1]);
  const [study,record]=useState<StudyInput>();
  const [result,show]=useState<Result>();
  const [error,fail]=useState("");
  const [busy,wait]=useState(false);
  function clear(){show(undefined);fail("")}
  function reset(d:Dataset,imported:boolean){
    clear();mark(false);setData(d);setManual(imported);setProfiles([0,1]);setMission(String(d.mission));
    select(d.features.map((_,i)=>i).slice(0,12));
    if(d.rows[0]?.subject)setModel("cox");
  }
  useEffect(()=>{
    let live=true;
    api.get<Dataset>(url+"/survival").then(r=>{if(live){setSnapshot(r.data);reset(r.data,false)}})
      .catch(e=>{if(live)fail(getErrorMessage(e))});
    return ()=>{live=false};
  },[url]);
  function load(input:string,hours:number){
    try{reset(parseStudy(input,hours),true)}catch(e){fail(getErrorMessage(e))}
  }
  async function fit(e:FormEvent){
    e.preventDefault();
    if(!data||busy||pending)return;
    clear();wait(true);
    try{
      const rows=data.rows.map(({label,values,...other})=>{
        if(selected.some(i=>!values[i]))throw Error("Falta uma leitura em "+label+". Complete a covariável ou desmarque-a.");
        return {...other,values:selected.map(i=>values[i])};
      });
      const input={model,mission:Number(mission),
        profiles,features:selected.map(i=>data.features[i]),rows};
      const response=await api.post<Result>("/systems/analysis/survival",input);
      record(input);
      show(response.data);
    }catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  if(!data||!snapshot)return <p>{error||"Carregando amostra…"}</p>;
  const longitudinal=!!data.rows[0]?.subject;
  return <form className="survival" onSubmit={fit} onChange={clear}>
    <fieldset disabled={busy}>
      <p>{manual?"Amostra temporária":"Dados da versão"} · {data.rows.length} registros. Aplique o perfil após o ajuste para recalcular a missão.</p>
      {data.reason&&<p className="versions-note">{data.reason}</p>}
      {!!data.excluded.length&&<p>Sem vínculo individual ou sem variação entre unidades · {data.excluded.join(", ")}.</p>}
      <details><summary>Estudo com dados independentes ou intervalos por unidade</summary>
        <p>CSV simples · tempo;evento;carga ou id;inicio;fim;evento;carga. Use 1 para falha e 0 para censura ou fim de intervalo sem falha. Tempos em horas. Uma falha terminal por unidade.</p>
        <textarea aria-label="Dados do estudo" value={text} rows={4} onChange={e=>{write(e.target.value);mark(true)}} placeholder="tempo;evento;carga"/>
        <input aria-label="Abrir CSV" type="file" accept=".csv,.txt,.tsv" onChange={async e=>{
          const f=e.target.files?.[0];if(f)try{write(await f.text());mark(true)}catch{fail("Falha na leitura do arquivo.")}
        }}/>
        <button type="button" onClick={()=>load(text,snapshot.mission)}>Usar dados informados</button>
      </details>
      {pending&&<p className="versions-note">Clique em Usar dados informados para atualizar a amostra.</p>}
      <button type="button" onClick={()=>{write(example);load(example,15)}}>Carregar exemplo fictício</button>
      {(manual||pending)&&<button type="button" onClick={()=>reset(snapshot,false)}>Voltar à versão</button>}
      {!data.features.length&&!data.reason&&<p>Cadastre uma covariável por observação, incluindo as suspensões, e calcule uma nova versão.</p>}
      {!!data.features.length&&<>
        <h3>Covariáveis</h3>
        {data.features.map((f,i)=><div key={i} className="sr-field">
          <label><input type="checkbox" checked={selected.includes(i)} onChange={e=>select(e.target.checked?[...selected,i]:selected.filter(j=>j!==i))}/>
          {f.name} {f.unit} · {data.rows.filter(r=>!!r.values[i]).length}/{data.rows.length}</label>
          <select aria-label={"Tipo de "+f.name} value={f.kind} disabled={!manual} onChange={e=>setData({...data,
            features:data.features.map((x,j)=>i===j?{...x,kind:e.target.value as Feature["kind"]}:x)})}>
            <option value="numeric">Numérica</option><option value="binary">Binária</option><option value="category">Categórica</option>
          </select></div>)}
        <div className="version-pair">
          <label>Modelo de regressão<select value={model} onChange={e=>setModel(e.target.value)}>
            <option value="cox">Cox PH</option>
            {!longitudinal&&<><option value="weibull_ph">Weibull PH</option><option value="weibull_aft">Weibull AFT</option><option value="lognormal_aft">Lognormal AFT</option></>}
          </select></label>
          <label>Missão (h)<input type="number" min="0" step="any" required value={mission} onChange={e=>setMission(e.target.value)}/></label>
          {profiles.map((v,k)=><label key={k}>Perfil {k?"B":"A"}<select value={v} onChange={e=>setProfiles(profiles.map((x,i)=>k===i?Number(e.target.value):x))}>
            {data.rows.map((r,i)=><option value={i} key={i}>{r.label} · {selected.map(j=>data.features[j].name+" "+(r.values[j]||"—")).join(", ")}</option>)}
          </select></label>)}
        </div>
        <button disabled={pending||busy||!selected.length||data.rows.length<3} type="submit">{busy?"Ajustando…":"Ajustar modelo"}</button>
        {data.rows.length<3&&<p>Informe pelo menos três registros.</p>}
      </>}
    </fieldset>
    {error&&<p role="alert">{error}</p>}
    {result&&<Results result={result} mission={mission}/>}
    {result&&study&&<ApplyProfile study={study} onClose={onClose}/>}
  </form>;
}
