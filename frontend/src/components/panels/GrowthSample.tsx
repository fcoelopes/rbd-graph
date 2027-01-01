import {useState} from "react";
import {api,getErrorMessage} from "../../api/client";

export function GrowthSample(){
  const [mode,setMode]=useState("grouped");
  const [input,setInput]=useState("");
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  async function fit(){
    setBusy(true);
    try{
      const rows=input.trim().split(/\n/).map(s=>s.trim().split(/[;\s]+/).map(v=>Number(v.replace(",","."))));
      const {data}=await api.post("/systems/analysis/crow",{mode,rows});
      setMessage(data.events+" falhas · β "+data.beta.toPrecision(7)+" · λ "+data.lambda_.toPrecision(7));
    }catch(e){setMessage(getErrorMessage(e));}
    finally{setBusy(false);}
  }
  return <details className="fit-section fit-fold">
    <summary>Ajuste independente · grupos e frotas</summary>
    <label className="fit-select">Dados por linha
      <select disabled={busy} value={mode} onChange={e=>{setMode(e.target.value);setInput("");setMessage("");}}>
        <option value="grouped">Fim do intervalo (h) e contagem</option>
        <option value="multiple">Exposição (h) e TTE de cada sistema</option>
      </select>
    </label>
    <small>{mode==="grouped"?"Desde 0 h, inclua intervalos sem falhas. Use contagens do intervalo.":"Sistemas independentes com λ e β comuns. Uma linha por sistema, inclusive sem eventos."} Encerramento por tempo. Separe colunas com ponto e vírgula.</small>
    <textarea rows={4} style={{width:"100%",boxSizing:"border-box"}} aria-label="Históricos de falhas" disabled={busy}
      placeholder={mode==="grouped"?"10;2\n20;6":"100;14;42\n120;18;88"} value={input}
      onChange={e=>{setInput(e.target.value);setMessage("");}}/>
    <button type="button" disabled={busy||!input.trim()} onClick={fit}>Ajustar sem alterar o bloco</button>
    <div role="status">{message}</div>
  </details>;
}
