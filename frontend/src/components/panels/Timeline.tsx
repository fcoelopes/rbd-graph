import {useEffect,useState} from "react";
import {api,getErrorMessage} from "../../api/client";
import type {Version} from "./comparison";
import "./timeline.css";

type Point={
  label:string;value:number|string;epoch?:number|null;action?:string;actions?:string[];
  date?:string;code?:string;kind?:string;cause?:string;notes?:string;ttr?:number|null;
  fef?:number|null;conditions?:string[];
};
type Series={label:string;axis:string;numeric:boolean;points:Point[]};
type Group=Series&{variables:Series[];censored:Point[];fixed:string[]};
type TimelineData={groups:Group[];versions:Version[]};
type Detection={detected:number[];map_run_lengths:number[];
  regimes:{start:number;end:number;n:number;mean:number;std:number;trend:string}[]};
const format=(x:number|string)=>typeof x==="string"?x:x.toLocaleString("pt-BR",{maximumSignificantDigits:6});
const actions=(p:Point)=>p.actions??(p.action?[p.action]:[]);
function stamp(v:Version){
  return new Date(v.created.replace(/\[.*\]$/,"").replace(/(\.\d{3})\d+/,"$1")).toLocaleString("pt-BR");
}
function indicators(rows:Version[]):Series[]{
  const metrics=["reliability","system_r","availability","mttf","hazard","beta","mttr","birnbaum","criticality"] as const;
  const names=["R do bloco","R do sistema","Disponibilidade",rows[0]?.model==="repairable_crow"?"1/ρ (h)":"MTTF (h)","Taxa de falha (/h)","β Crow","MTTR (h)","Birnbaum","Criticidade"];
  return metrics.map((key,i)=>({
    label:"Versões · "+names[i],axis:"versions",numeric:true,
    points:rows.flatMap((r,i)=>r[key]==null?[]:[{label:stamp(r)+" · "+(r.baseline||r.id.slice(0,8)),
      value:r[key],epoch:r.exposure,
      actions:i>0&&r.actions>rows[i-1].actions?["Aumento de "+(r.actions-rows[i-1].actions)+" no número de falhas com ação"]:[],
      conditions:[r.failures+" falhas",r.actions+" com ação",r.variables+" covariáveis"]}])
  })).filter(s=>s.points.length);
}
function Plot({points,detected}:{points:Point[];detected:number[]}){
  const y=points.map(p=>Number(p.value));
  const low=Math.min(...y),high=Math.max(...y);
  const X=(i:number)=>60+600*i/Math.max(1,y.length-1);
  const Y=(v:number)=>high===low?86:148-124*(v-low)/(high-low);
  return <svg viewBox="0 0 690 182" role="img" aria-label="Série em ordem de observação com ações e alertas de mudança">
    {[...new Set([low,(low+high)/2,high])].map(v=><g key={v}>
      <path stroke="#dce4eb" d={"M60 "+Y(v)+"h600"}/><text x="55" textAnchor="end" y={Y(v)+4}>{v.toLocaleString("pt-BR",{maximumSignificantDigits:3,notation:"compact"})}</text>
    </g>)}
    <polyline fill="none" stroke="#1764ab" strokeWidth="2" points={y.map((v,i)=>X(i)+","+Y(v)).join(" ")}/>
    {points.map((p,i)=><g key={i}>
      {actions(p).length>0&&<path stroke="#098479" strokeDasharray="4 3" d={"M"+X(i)+" 10v146"}/>}
      {detected.includes(i)&&<path stroke="#bf4e16" strokeWidth="2" d={"M"+X(i)+" 12v146"}/>}
      <circle cx={X(i)} cy={Y(y[i])} r={detected.includes(i)?5:3} fill={detected.includes(i)?"#bf4e16":actions(p).length?"#098479":"#1764ab"}>
        <title>{p.label+" · "+format(p.value)+" "+actions(p).join(" / ")}</title>
      </circle>
      {(i===0||i===points.length-1||(i%Math.ceil(points.length/8)===0&&i<points.length-1-points.length/16))&&
        <text x={X(i)} y="175" textAnchor="middle">{i+1}</text>}
    </g>)}
  </svg>;
}

function Analysis({series,group}:{series:Series;group:Group}){
  const [lambda,setLambda]=useState("50");
  const [result,setResult]=useState<Detection>();
  const [error,fail]=useState("");
  const [busy,wait]=useState(false);
  const [page,setPage]=useState(0);
  const points=series.points.slice(-500);
  const rows=series.axis==="failures"?[...points,...group.censored]:points;
  const changes=result?.detected??[];
  const numeric=series.numeric&&points.length>0;
  async function run(){
    wait(true);fail("");setResult(undefined);
    try{
      const {data}=await api.post<Detection>("/systems/analysis/bocpd",{
        values:points.map(p=>p.value),hazard_lambda:Number(lambda)});
      setResult(data);setPage(Math.floor((data.detected[0]??0)/25));
    }catch(e){fail(getErrorMessage(e))}finally{wait(false)}
  }
  return <>
    {series.axis==="versions"?<p>Mesma missão, Bx, modelo e cenário. Uma versão por combinação de falhas, suspensões e exposição. Estimativas acumuladas podem ser correlacionadas.</p>:
      <p>{series.axis==="interval"?"Um ponto por intervalo, sem preencher lacunas.":"Ordem dos registros. Somente o TBF acumulado fornece a exposição de um ativo reparável."} {group.fixed.join(" · ")}</p>}
    {series.points.length>500&&<p>Exibindo as últimas 500 observações de {series.points.length}.</p>}
    {numeric&&<><Plot points={points} detected={changes}/>
      <small>Eixo X · ordem da amostra ({points.length}) · <b className="tl-action">Verde tracejado · {series.axis==="versions"?"aumento de registros com ação":"falha com ação"}</b> · <b className="tl-alert">Laranja · alerta BOCPD</b></small></>}
    {numeric&&points.length>=6?<form onSubmit={e=>{e.preventDefault();void run()}}>
      <label>Duração esperada do regime (observações)
        <input type="number" required min="2" max="10000" step="any" value={lambda} disabled={busy}
          onChange={e=>{setLambda(e.target.value);setResult(undefined);fail("")}}/></label>
      <button disabled={busy}>{busy?"Analisando…":"Executar BOCPD"}</button>
    </form>:<p>{series.numeric?"A regra de alerta precisa de pelo menos 6 observações.":"BOCPD disponível para séries numéricas sem censuras misturadas."}</p>}
    {error&&<p role="alert">{error}</p>}
    {result&&<section className="tl-results">
      <strong>{changes.length?"Alertas nas amostras "+changes.map(i=>i+1).join(", "):"Nenhuma mudança detectada"}</strong>
      <p>O alerta indica queda abrupta no comprimento mais provável do regime (MAP). A coincidência com uma ação não comprova seu efeito.</p>
      <div className="version-table"><table><thead><tr><th>Amostras</th><th>Média</th><th>Desvio padrão</th><th>Tendência</th></tr></thead>
        <tbody>{result.regimes.map(r=><tr key={r.start}><th>{r.start+1}–{r.end}</th><td>{format(r.mean)}</td><td>{format(r.std)}</td><td>{r.trend}</td></tr>)}</tbody></table></div>
    </section>}
    <p>As ações aparecem junto à falha registrada. A data da ocorrência pode diferir da execução da ação. Suspensões (C) ficam fora da detecção.</p>
    <div className="version-table"><table><thead><tr><th>Amostra</th><th>Valor</th><th>Contexto e intervenções</th>{result&&<th>MAP</th>}</tr></thead>
      <tbody>{rows.slice(page*25,page*25+25).map((p,j)=>{
        const i=page*25+j;
        return <tr key={i} className={changes.includes(i)?"tl-change":""}>
          <th>{i<points.length?(i+1)+" · ":""}{p.label}{p.epoch!=null&&<small>{format(p.epoch)} h acumuladas</small>}{p.date&&<small>{p.date}</small>}</th>
          <td>{format(p.value)}</td>
          <td>{changes.includes(i)&&<b className="tl-alert">Alerta de mudança · </b>}
            {[p.code,p.kind,p.cause,p.ttr!=null?"TTR "+format(p.ttr)+" h":"",p.fef!=null?"FEF "+format(100*p.fef)+"%":"",p.notes,...(p.conditions??[])].filter(Boolean).join(" · ")}
            {actions(p).map((a,k)=><small className="tl-action" key={k}>{a}</small>)}</td>
          {result&&<td>{result.map_run_lengths[i]??"—"}</td>}
        </tr>
      })}</tbody></table></div>
    {rows.length>25&&<footer><button disabled={!page} onClick={()=>setPage(page-1)}>Anterior</button>
      {page+1} / {Math.ceil(rows.length/25)}<button disabled={(page+1)*25>=rows.length} onClick={()=>setPage(page+1)}>Próxima</button></footer>}
  </>;
}

export function Timeline({url}:{url:string}){
  const [data,setData]=useState<TimelineData>();
  const [error,fail]=useState("");
  const [mode,choose]=useState(0);
  const [metric,select]=useState(0);
  useEffect(()=>{
    let live=true;
    api.get<TimelineData>(url+"/timeline").then(r=>{if(live)setData(r.data)}).catch(e=>{if(live)fail(getErrorMessage(e))});
    return ()=>{live=false};
  },[url]);
  if(error)return <p role="alert">{error}</p>;
  if(!data)return <p>Carregando linha do tempo…</p>;
  const group=data.groups[mode];
  const series=[group,...group.variables,...indicators(data.versions)];
  return <div className="timeline">
    {data.groups.length>1&&<label>Modo de falha<select value={mode} onChange={e=>{choose(Number(e.target.value));select(0)}}>
      {data.groups.map((g,i)=><option key={i} value={i}>{g.label}</option>)}</select></label>}
    <label>Série da linha do tempo<select value={metric} onChange={e=>select(Number(e.target.value))}>
      {series.map((s,i)=><option key={i} value={i}>{s.label}</option>)}</select></label>
    <Analysis key={mode+"-"+metric} series={series[metric]} group={group}/>
  </div>;
}
