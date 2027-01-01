import {useState,useEffect} from "react";
import {api,getErrorMessage} from "../../api/client";
import {useResultsStore} from "../../store/results";

type RecordValue = Record<string,unknown>;
type Props = {system:string; time:number; blocks:RecordValue[]; ci:RecordValue; result:RecordValue;
  visible:boolean; toggle:(value:boolean)=>void};

export function ConfidenceControls({system,time,blocks,ci,result,visible,toggle}:Props) {
  const [method,setMethod]=useState(String(ci.method==="lr"?"lr":"fisher"));
  const [level,setLevel]=useState(String(ci.level??.95));
  const [side,setSide]=useState(String(ci.side??"both"));
  const [times,setTimes]=useState<Record<string,string>>({});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    setMethod(ci.method==="lr"?"lr":"fisher");
    setLevel(String(ci.level??.95));
    setSide(String(ci.side??"both"));
    setTimes({});
    setError("");
  },[result]);
  function exposure(block:RecordValue) {
    const crowd=(block.confidence as {crow?:RecordValue}|undefined)?.crow;
    return times[String(block.name)]??(crowd?.termination==="time"?String(crowd.exposure):"");
  }
  async function apply(){
    setBusy(true);
    setError("");
    try {
      const exposures=Object.fromEntries(blocks.filter(b=>exposure(b)!=="").map(b=>[b.name,Number(exposure(b))]));
      const {data}=await api.post("/systems/"+encodeURIComponent(system)+"/confidence",
        {t:time,bx:ci.bx??10,method,level:Number(level),side,exposures});
      // A later analysis or a switch to another system supersedes this request.
      if(useResultsStore.getState().lastResult===result) useResultsStore.setState({lastResult:data});
    } catch(e){setError(getErrorMessage(e));}
    finally{setBusy(false);}
  }
  return <details className="fit-section">
    <summary style={{cursor:"pointer",fontWeight:600}}>Limites de confiança</summary>
    <fieldset disabled={busy} style={{display:"grid",gap:8,border:0,padding:"10px 0",minWidth:0}}>
      <label className="fit-select">Método do IC
        <select value={method} onChange={e=>setMethod(e.target.value)}>
          <option value="fisher">Fisher Matrix</option><option value="lr">Likelihood Ratio</option>
        </select>
      </label>
      <label className="fit-select">Nível do IC
        <input type="number" list="crow-levels" step="any" min="0.500001" max="0.999999"
          value={level} onChange={e=>setLevel(e.target.value)}/>
        <datalist id="crow-levels">{[.90,.95,.99].map(v=><option key={v} value={v}>{v*100}%</option>)}</datalist>
        <small>Fração entre 0,5 e 1. Ex. 0,90 para 90%.</small>
      </label>
      <label className="fit-select">Tipo de limite
        <select value={side} onChange={e=>setSide(e.target.value)}>
          <option value="both">Bilateral</option><option value="lower">Inferior</option><option value="upper">Superior</option>
        </select>
      </label>
      {blocks.length>0 && <details>
        <summary>Exposição Crow-AMSAA (opcional)</summary>
        <small>Em branco, encerra na última falha. Para ensaio com duração fixa, informe as horas totais em operação. Vale apenas para esta análise.</small>
        {blocks.map(b=><label key={String(b.name)} className="fit-select">{String(b.name)} · total (h)
          <input type="number" step="any" min="0" value={exposure(b)} placeholder="Até a última falha"
            onChange={e=>setTimes({...times,[String(b.name)]:e.target.value})}/>
        </label>)}
      </details>}
      <label><input type="checkbox" checked={visible} onChange={e=>toggle(e.target.checked)}/> Exibir limites nos gráficos</label>
      <button type="button" className="primary" onClick={apply}>{busy?"Calculando…":"Aplicar aos dados salvos"}</button>
      {error&&<small role="alert">{error}</small>}
    </fieldset>
  </details>;
}
