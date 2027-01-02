import {ApplyProfile,type StudyInput} from "./OperatingScenario";
import {useState,useEffect,type FormEvent} from "react";
import {api,getErrorMessage} from "../../api/client";
import {fleetExample,recurrentCSV} from "./recurrentData";
import type {Dataset,Feature} from "./survivalData";
import "./survival.css";

type Data=Dataset&{units:string[]};
type Fit={
  model:string;units:number;failures:number;exposure:number;log_likelihood:number;
  references:string[];warnings:string[];strata?:number;shape?:number;shape_se?:number;lambda_centered?:number;
  forecasts?:{expected:number;reliability:number}[];
  effects:{name:string;coef:number;ratio:number;se:number;low:number;high:number;p:number}[];
};
const fmt=(v:number)=>v.toLocaleString("pt-BR",{maximumSignificantDigits:6});
function Summary({r,age,mission}:{r:Fit;age:string;mission:string}){
  return <section className="sr-result" aria-live="polite">
    <h3>{r.failures} falhas · {r.units} {r.units===1?"unidade":"unidades"} · {fmt(r.exposure)} h de exposição</h3>
    {r.forecasts?<><p>β {fmt(r.shape!)} · EP {fmt(r.shape_se!)} · λ na média ponderada pela exposição {fmt(r.lambda_centered!)}</p>
      <strong>Próximas {mission} h a partir de {age} h</strong>
      <div className="version-pair">{r.forecasts.slice(0,r.effects.length?2:1).map((p,i)=><div key={i}>
        <p>{r.effects.length?"Perfil "+(i?"B":"A")+" · ":""}{fmt(p.expected)} falhas esperadas</p>
        <strong>{fmt(100*p.reliability)}% sem falhas</strong>
        <div className="sr-bar"><div style={{width:(100*p.reliability)+"%"}}/></div>
      </div>)}</div>
      <small>Projeção com condições constantes, mantendo a idade operacional após reparos mínimos.</small></>:
      <p>{r.strata} estrato(s) com falhas · Empates de Breslow · Erros padrão robustos agrupados por unidade</p>}
    <p>Log-verossimilhança {r.forecasts?"":"parcial"} · {fmt(r.log_likelihood)}</p>
    {r.references.length>0&&<p>Referências · {r.references.join(", ")}</p>}
    {!!r.effects.length&&<><div className="version-table"><table>
      <thead><tr><th>Covariável</th><th>Coef.</th><th>EP</th><th>Razão</th><th>IC 95%</th><th>p</th></tr></thead>
      <tbody>{r.effects.map((e,i)=><tr key={i}><th>{e.name}</th><td>{fmt(e.coef)}</td><td>{fmt(e.se)}</td><td>{fmt(e.ratio)}</td>
        <td>{fmt(e.low)} a {fmt(e.high)}</td><td>{fmt(e.p)}</td></tr>)}</tbody>
    </table></div><p>Razão de {r.model.startsWith("pwp")?"riscos para a mesma ordem de falha":"intensidades"} por unidade ou categoria em relação à referência, mantendo as demais condições.</p></>}
    {r.warnings.map(w=><p className="versions-note" key={w}>{w}</p>)}
  </section>;
}

export function Recurrent({url,onClose}:{url:string;onClose:()=>void}){
  const [data,set]=useState<Data>();
  const [source,origin]=useState("Bloco");
  const [units,include]=useState<string[]>([]);
  const [selected,select]=useState<number[]>([]);
  const [text,write]=useState("");
  const [pending,mark]=useState(false);
  const [model,choose]=useState("nhpp");
  const [mission,horizon]=useState("");
  const [age,clock]=useState("");
  const [profiles,compare]=useState([0,0]);
  const [busy,wait]=useState(false);
  const [error,fail]=useState("");
  const [study,record]=useState<StudyInput>();
  const [result,show]=useState<Fit>();
  const rows=data?.rows.filter(r=>units.includes(r.subject!))??[];
  function clear(){show(undefined);fail("")}
  function load(d:Data,label:string){
    clear();set(d);origin(label);mark(false);choose("nhpp");
    include([...new Set(d.rows.map(r=>r.subject!))]);
    select(d.features.flatMap((_,i)=>{
      const values=d.rows.map(r=>r.values[i]);
      return !values.includes("")&&new Set(values).size>1?[i]:[];
    }).slice(0,12));
    horizon(String(d.mission));clock(String(d.rows.reduce((v,r)=>Math.max(v,r.stop),0)));
    compare([0,d.rows.length>1?1:0]);
  }
  async function fetchData(fleet:boolean){
    clear();wait(true);
    try{load((await api.get<Data>(url+"/recurrent"+(fleet?"?fleet=true":""))).data,fleet?"Frota da versão":"Bloco")}
    catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  useEffect(()=>{void fetchData(false)},[url]);
  function parse(input:string,example=false){
    try{load(recurrentCSV(input,example?10:Number(mission)||100),example?"Frota fictícia":"CSV temporário")}
    catch(e){fail(getErrorMessage(e))}
  }
  async function run(e:FormEvent){
    e.preventDefault();
    if(!data||busy||pending)return;
    clear();wait(true);
    try{
      const series=rows.map(r=>{
        if(selected.some(i=>!r.values[i]))throw Error("Falta leitura em "+r.subject+" entre "+r.start+" e "+r.stop+" h.");
        return {subject:r.subject,start:r.start,stop:r.stop,event:r.event,values:selected.map(i=>r.values[i])};
      });
      const input={
        model,rows:series,features:selected.map(i=>data.features[i]),profiles,
        mission:model==="nhpp"?Number(mission):1,age:model==="nhpp"?Number(age):0,
      };
      const {data:fit}=await api.post<Fit>("/systems/analysis/recurrent",input);
      record(input);
      show(fit);
    }catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  return <form className="survival" onSubmit={run} onChange={clear}>
    <fieldset disabled={busy}>
      <button type="button" onClick={()=>fetchData(false)}>Usar bloco</button>
      <button type="button" onClick={()=>fetchData(true)}>Usar frota Crow</button>
      <button type="button" onClick={()=>{const s=fleetExample();write(s);parse(s,true)}}>Exemplo com 10 motores</button>
      <details><summary>Importar intervalos por unidade</summary>
        <p>id;inicio;fim;evento;carga · 1 indica falha no fim do intervalo e 0 indica operação sem falha. Use idade operacional acumulada em horas.</p>
        <textarea aria-label="Intervalos recorrentes" rows={5} value={text} onChange={e=>{write(e.target.value);mark(true)}}/>
        <input type="file" aria-label="Abrir CSV recorrente" accept=".csv,.tsv,.txt" onChange={async e=>{
          const f=e.target.files?.[0];if(f)try{write(await f.text());mark(true)}catch{fail("Falha ao ler CSV.")}
        }}/>
        <button type="button" onClick={()=>parse(text)}>Usar intervalos</button>
      </details>
      {pending&&<p>Clique em Usar intervalos para atualizar o estudo.</p>}
      {data?.reason&&<p>{data.reason}</p>}
      {data&&data.rows.length>0&&<>
        <p>{source} · {units.length} unidades · {rows.length} intervalos · {rows.reduce((n,r)=>n+r.event,0)} falhas. Aplique o perfil após o ajuste para recalcular a missão.</p>
        {source==="Frota da versão"&&<details open><summary>Selecione apenas unidades comparáveis</summary>
          {data.units.map(u=><label key={u}><input type="checkbox" checked={units.includes(u)} onChange={e=>{
            include(e.target.checked?[...units,u]:units.filter(v=>v!==u));compare([0,0])
          }}/>{u} </label>)}
        </details>}
        <label>Modelo recorrente<select value={model} onChange={e=>choose(e.target.value)}>
          <option value="nhpp">NHPP · Crow-AMSAA com covariáveis</option>
          <option value="ag">Andersen–Gill</option><option value="pwp_total">PWP · tempo total</option>
          <option value="pwp_gap">PWP · tempo desde a última falha</option>
        </select></label>
        <p>{model==="nhpp"?"Lei de potência. Sem covariáveis selecionadas, ajusta o Crow-AMSAA básico.":model==="ag"?"Cada unidade volta ao conjunto em risco após a falha.":"A próxima falha só entra em risco após a anterior. Cada ordem tem seu risco basal."}</p>
        {model!=="nhpp"&&units.length<2&&<p className="versions-note">Use pelo menos duas unidades comparáveis e uma covariável.</p>}
        {!!data.excluded.length&&<p>Leituras pontuais sem exposição associada · {[...new Set(data.excluded)].join(", ")}</p>}
        {data.features.some(f=>f.name.startsWith("S · "))&&<small>S · covariável compartilhada pelo sistema</small>}
        {data.features.map((f,i)=><div className="sr-field" key={i}>
          <label><input type="checkbox" checked={selected.includes(i)} onChange={e=>select(e.target.checked?[...selected,i]:selected.filter(j=>j!==i))}/>
            {f.name} {f.unit} · {rows.filter(r=>r.values[i]).length}/{rows.length}</label>
          <select aria-label={"Tipo de "+f.name} disabled={source!=="CSV temporário"} value={f.kind}
            onChange={e=>set({...data,features:data.features.map((x,j)=>i===j?{...x,kind:e.target.value as Feature["kind"]}:x)})}>
            <option value="numeric">Numérica</option><option value="category">Categórica</option><option value="binary">Binária</option>
          </select>
        </div>)}
        {model==="nhpp"&&<div className="version-pair">
          <label>Idade inicial (h)<input required type="number" min="0" step="any" value={age} onChange={e=>clock(e.target.value)}/></label>
          <label>Missão (h)<input required type="number" min="0" step="any" value={mission} onChange={e=>horizon(e.target.value)}/></label>
          {!!selected.length&&profiles.map((v,k)=><label key={k}>Perfil {k?"B":"A"}<select value={v} onChange={e=>compare(profiles.map((x,i)=>k===i?Number(e.target.value):x))}>
            {rows.map((r,i)=><option key={i} value={i}>{r.subject} · {fmt(r.stop)} h · {selected.map(j=>data.features[j].name+" "+(r.values[j]||"—")).join(", ")}</option>)}
          </select></label>)}
        </div>}
        <button type="submit" disabled={pending||busy||rows.length<2||(model!=="nhpp"&&(units.length<2||!selected.length))}>Ajustar recorrências</button>
      </>}
      {busy&&<p>Processando…</p>}
    </fieldset>
    {error&&<p role="alert">{error}</p>}
    {result&&<Summary r={result} age={age} mission={mission}/>}
    {result&&study&&<ApplyProfile study={study} onClose={onClose}/>}
  </form>;
}
