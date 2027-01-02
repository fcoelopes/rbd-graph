import {CrowExtended} from "./CrowExtended";
import {useEffect, useRef, useState, type FormEvent} from "react";
import type {Block} from "../../types/api";
import {getErrorMessage} from "../../api/client";
import {modes, study, type Mode, type Results} from "../../api/rga";
import {RgaChart} from "./RgaChart";
import "./rga.css";

const fmt=(v:number|null)=>v==null?"—":v.toLocaleString("pt-BR",{maximumSignificantDigits:6});
const hours=(v:number|null)=>v==null?"—":fmt(v)+" h";
function values(text:string) {
  return text.trim().split(/[;\s]+/).map(x=>{
    const n=Number(x.replace(",","."));
    if(!x || !Number.isFinite(n))throw new Error("Separe valores numéricos por espaço, linha ou ponto e vírgula.");
    return n;
  });
}
function source(block?:Block) {
  let total=0;
  const times=block?.ttf.map(t=>String(Number((total+=t).toPrecision(15))))??[];
  return {name:block?.name??"", events:times.join("\n"), fixed:block?.observation_end!=null,
    end:String(block?.observation_end??""), frozen:block?.crow_scenario==="rga_frozen"};
}

function Metrics({items}:{items:[string,string][]}){
  return <dl>{items.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>;
}

function Report({data,events,confidence}:{data:Results;events:number[];confidence:number}) {
  const {baseline,n,end}=data;
  return <section className="rga-output" aria-live="polite">
    <div className="rga-context">{n} eventos · {hours(end)} · β global {fmt(baseline.beta)}</div>
    {data.mode==="goal"&&<>
      <h3>{data.result.demonstrated?"Meta demonstrada":"Meta ainda não demonstrada"}</h3>
      <Metrics items={[["MTBF instantâneo",hours(baseline.mtbf)],["Limite inferior · "+confidence+"%",hours(data.result.lower)],
        ["Meta",hours(data.result.target)],["Horas adicionais (estimativa)",hours(data.result.remaining)]]}/>
      <p>O limite inferior unilateral de Crow precisa alcançar a meta. {data.result.status==="met"
        ?"A estimativa pontual já atingiu a meta."
        :data.result.status==="projected"?"A tendência cruza a meta em "+hours(data.result.crossing)+". A projeção pontual não garante a demonstração estatística."
        :data.result.status==="overflow"?"O prazo excede a faixa numérica.":"Não há cruzamento futuro neste cenário."}</p>
      {(data.result.crossing??0)>5*end&&<p>O gráfico mostra até cinco vezes a exposição atual. A meta está além desse horizonte.</p>}
    </>}
    {data.mode==="duane"&&<>
      <h3>Duane e Crow-AMSAA</h3>
      <Metrics items={[["α de Duane",fmt(data.result.alpha)],["b",fmt(data.result.b)],["R² em log",fmt(data.result.r2)],
        ["1 − β de Crow",fmt(1-baseline.beta)],["MTBF acum. Duane",hours(data.result.cumulative)],
        ["MTBF inst. Duane",hours(data.result.instantaneous)]]}/>
      <p>Regressão de ln(t/N) em ln(t) nos tempos de falha. A curva Crow usa máxima verossimilhança. R² descreve o ajuste visual.</p>
    </>}
    {data.mode==="slope"&&<>
      <h3>Intervenção em {hours(data.result.change)}</h3>
      <table><thead><tr><th>Segmento</th><th>Falhas</th><th>β</th><th>λ</th><th>MTBF final</th></tr></thead>
        <tbody>{[data.result.before,data.result.after].map((m,i)=><tr key={i}><th>{i?"Depois":"Antes"}</th>
          <td>{i?data.result.n2:data.result.n1}</td><td>{fmt(m.beta)}</td><td>{fmt(m.scale)}</td><td>{hours(m.mtbf)}</td></tr>)}</tbody></table>
      <p>O segundo ajuste preserva a contagem anterior à intervenção. A comparação é descritiva e não estabelece causalidade.</p>
    </>}
    {data.mode==="gaps"&&<>
      <h3>{data.result.retained} falhas mantidas · {data.result.excluded} excluídas</h3>
      <Metrics items={[["Tempo observado",hours(data.result.observed_hours)],["β ajustado",fmt(data.result.model.beta)],
        ["λ ajustado",fmt(data.result.model.scale)],["MTBF instantâneo",hours(data.result.model.mtbf)]]}/>
      <table><thead><tr><th>Intervalo (h)</th><th>Falhas esperadas na lacuna</th></tr></thead>
        <tbody>{data.result.missing.map(g=><tr key={g.start}><td>({fmt(g.start)}, {fmt(g.end)}]</td><td>{fmt(g.expected)}</td></tr>)}</tbody></table>
      <p>A contagem nas lacunas é desconhecida. O ajuste usa apenas as janelas observadas e preserva a idade do sistema.</p>
    </>}
    <RgaChart data={data} events={events}/>
  </section>;
}

export function RgaDialog({blocks,selected,onClose}:{blocks:Block[];selected?:string;onClose:()=>void}){
  const assets=blocks.filter(b=>b.model_type==="repairable_crow");
  const dialog=useRef<HTMLDialogElement>(null);
  const [input,setInput]=useState(()=>source(assets.find(b=>b.name===selected)??assets[0]));
  const [extended,setExtended]=useState(false);
  const [mode,setMode]=useState<Mode>("goal");
  const [confidence,setConfidence]=useState(90);
  const [target,setTarget]=useState("");
  const [change,setChange]=useState("");
  const [gaps,setGaps]=useState("");
  const output=useRef<HTMLDivElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [report,setReport]=useState<{data:Results;events:number[]}|null>(null);
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    return ()=>el.close();
  },[]);
  useEffect(()=>{
    if ((report || error) && window.matchMedia("(max-width: 720px)").matches)
      output.current?.scrollIntoView({block:"start"});
  },[report,error]);
  function clear(){ setReport(null);setError(""); }
  async function run(e:FormEvent){
    e.preventDefault();
    clear();
    setBusy(true);
    try{
      const events=values(input.events);
      const intervals=mode==="gaps"?gaps.trim().split(/\n/).map(row=>{
        const pair=values(row);
        if(pair.length!==2)throw new Error("Informe início e fim de cada lacuna, uma por linha.");
        return pair;
      }):undefined;
      const data=await study({mode,events,end:input.fixed?Number(input.end):null,
        ...(mode==="goal"?{confidence:confidence/100,target:Number(target),frozen:input.frozen}:{}),
        change:mode==="slope"?Number(change):undefined,gaps:intervals});
      setReport({data,events});
    }catch(err){setError(getErrorMessage(err));}
    finally{setBusy(false);}
  }
  return <dialog className="rga-dialog" aria-labelledby="rga-name" ref={dialog} onCancel={onClose}>
    <header><div><small>RGA · Crow-AMSAA</small><h2 id="rga-name">Crescimento da confiabilidade</h2></div>
      <button type="button" aria-label="Fechar RGA" onClick={onClose}>×</button></header>
    <nav aria-label="Estudos RGA">{(Object.keys(modes) as Mode[]).map(m=>
      <button key={m} disabled={busy} aria-pressed={!extended && mode===m} onClick={()=>{clear();setExtended(false);setMode(m)}}>{modes[m]}</button>)}
      <button disabled={busy} aria-pressed={extended} onClick={()=>setExtended(true)}>Crow Extended</button>
    </nav>
    <div hidden={!extended}><CrowExtended assets={assets} selected={selected}/></div>
    {!extended && <div className="rga-body">
      <form onSubmit={run} onChange={clear}>
        <fieldset disabled={busy}>
          <label>Fonte dos dados<select value={input.name} onChange={e=>setInput(source(assets.find(b=>b.name===e.target.value)))}>
            {assets.map(b=><option key={b.name}>{b.name}</option>)}<option value="">Entrada manual</option>
          </select></label>
          <label>Tempos acumulados · TTE (h)<textarea required rows={5} value={input.events} readOnly={!!input.name}
            placeholder="2,7; 10,3; 12,5" onChange={e=>setInput({...input,events:e.target.value})}/></label>
          <label>Encerramento<select value={input.fixed?"time":"failure"} onChange={e=>setInput({...input,fixed:e.target.value==="time"})}>
            <option value="failure">Por falha</option><option value="time">Por tempo</option></select></label>
          {input.fixed&&<label>Exposição total (h)<input type="number" min="0.000000001" step="any" required value={input.end}
            onChange={e=>setInput({...input,end:e.target.value})}/></label>}
          {mode==="goal"&&<>
            <label>Meta de MTBF instantâneo (h)<input type="number" step="any" min="0.000000001" required placeholder="Ex. 60"
              value={target} onChange={e=>setTarget(e.target.value)}/></label>
            <label>Confiança unilateral<select value={confidence} onChange={e=>setConfidence(Number(e.target.value))}>
              {[80,90,95,99].map(c=><option key={c} value={c}>{c}%</option>)}</select></label>
            <label>Projeção<select value={input.frozen?"fixed":"continue"} onChange={e=>setInput({...input,frozen:e.target.value==="fixed"})}>
              <option value="continue">Continuar tendência</option><option value="fixed">Fixar intensidade atual</option></select></label>
          </>}
          {mode==="slope"&&<label>Hora da mudança<input type="number" step="any" min="0.000000001" required value={change}
            onChange={e=>setChange(e.target.value)}/></label>}
          {mode==="gaps"&&<label>Lacunas em horas · início; fim<textarea rows={3} required placeholder="500; 625"
            value={gaps} onChange={e=>setGaps(e.target.value)}/><small>Uma por linha. Exclui eventos após o início até o fim, inclusive.</small></label>}
          <button type="submit">{busy?"Calculando…":"Calcular estudo"}</button>
        </fieldset>
        <p>Estudo independente. Não altera o bloco nem os resultados do diagrama.</p>
      </form>
      <div className="rga-report" ref={output}>
      {report?<Report {...report} confidence={confidence}/>:<section className="rga-output">
        <h3>{modes[mode]}</h3>
        <p>{{goal:"Compare o MTBF demonstrado e seu limite inferior com a meta. Veja quanto tempo de ensaio a tendência sugere.",
          duane:"Compare a regressão log–log do MTBF acumulado com a curva Crow-AMSAA.",
          slope:"Informe quando o projeto ou a operação mudou. Cada segmento precisa de pelo menos duas falhas.",
          gaps:"Marque períodos sem registros confiáveis. Não use as lacunas para intervalos monitorados sem falhas."}[mode]}</p>
        {!input.name&&<p>Insira os tempos em ordem crescente, separados por espaço, linha ou ponto e vírgula.</p>}
        {error&&<p role="alert">{error}</p>}
      </section>}
      </div>
    </div>}
  </dialog>;
}
