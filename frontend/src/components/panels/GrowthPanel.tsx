import {GrowthSample} from "./GrowthSample";
import {useState} from "react";

const titles = {
  rate:"Intensidade acumulada (/h)", current:"Intensidade instantânea (/h)",
  mtbf:"MTBF acumulado (h)", local:"MTBF instantâneo (h)",
  count:"Falhas acumuladas", duane:"Duane · MTBF (log–log)",
  forecast:"Previsão · falhas adicionais", residual:"Resíduos · incremento de Λ"
};
type Key = keyof typeof titles;
type Growth = {
  forecast:number[][]; curves:Record<Exclude<Key,"residual"|"forecast">,number[][]>;
  observations:number[][]; stride:number; cumulative_rate:number; cumulative_mtbf:number;
  trend_p:number; cvm_p:number|null; cvm:number|null; beta_corrected:number|null;
  lambda_corrected:number|null; duane:number;
};
const fmt = (v:number|null) => v==null?"—":v.toLocaleString("pt-BR",{maximumSignificantDigits:6});

export function GrowthPanel({data,visible,side}:{data:unknown;visible:boolean;side:string}){
  const [key,select]=useState<Key>("rate");
  const g=data as Growth;
  if(!g?.curves)return null;
  const residual=key==="residual", log=key==="duane";
  const line=key==="residual"?[]:key==="forecast"?g.forecast:g.curves[key];
  const dots=key==="forecast"||key==="local"||key==="current"?[]:g.observations.map(([i,t,r])=>
    [t,residual?r:key==="count"?i:key==="rate"?i/t:t/i]);
  const bands=visible&&!residual&&key!=="forecast";
  const paths=[1,...(bands&&side!=="upper"?[2]:[]),...(bands&&side!=="lower"?[3]:[])];
  const xs=[...line,...dots].map(p=>p[0]);
  const ys=[...dots.map(p=>p[1]),...line.flatMap(p=>paths.map(i=>p[i]))];
  const xmax=Math.max(...xs), xmin=log?Math.min(...xs):0;
  const ymax=Math.max(...ys, residual?1:Number.MIN_VALUE), ymin=log?Math.min(...ys):0;
  function scale(v:number,lo:number,hi:number){
    const f=log?Math.log:(x:number)=>x;
    return (f(v)-f(lo))/(f(hi)-f(lo)||1);
  }
  const X=(v:number)=>55+235*scale(v,xmin,xmax);
  const Y=(v:number)=>161-144*scale(v,ymin,ymax);
  const tick=(v:number)=>v.toLocaleString("pt-BR",{maximumSignificantDigits:3,notation:v>99999||v>0&&v<.001?"scientific":"standard"});
  return <section className="fit-section">
    <strong>Crescimento da confiabilidade</strong>
    <div>Intensidade acumulada · {fmt(g.cumulative_rate)} /h</div>
    <div>MTBF acumulado · {fmt(g.cumulative_mtbf)} h</div>
    <div>Duane (1 − β) · {fmt(g.duane)}</div>
    <div>β corrigido · {fmt(g.beta_corrected)} · λ recalculado · {fmt(g.lambda_corrected)}</div>
    <small>Correção de viés para comparação. O diagrama usa máxima verossimilhança.</small>
    <label className="fit-select">Gráfico
      <select value={key} onChange={e=>select(e.target.value as Key)}>
        {Object.entries(titles).map(([k,v])=><option key={k} value={k}>{v}</option>)}
      </select>
    </label>
    <svg role="img" aria-label={titles[key]} viewBox="0 0 310 194" width="100%" style={{fontSize:10,fill:"currentColor"}}>
      {[0,.25,.5,.75,1].map(q=>{
        const y=log?Math.exp(Math.log(ymin)*(1-q)+Math.log(ymax)*q):ymax*q;
        return <g key={q}><path d={'M55 '+Y(y)+' h235'} stroke="currentColor" opacity=".18"/>
          <text x="51" y={Y(y)+3} textAnchor="end">{tick(y)}</text></g>;
      })}
      <text x="55" y="177">{tick(xmin)}</text><text x="290" y="177" textAnchor="end">{tick(xmax)}</text>
      <text x="170" y="189" textAnchor="middle">{key==="forecast"?"Horas após a observação":"Exposição (h)"}</text>
      {residual?<path d={'M55 '+Y(1)+' h235'} stroke="#1474bd" strokeDasharray="4 3"/>:
        paths.map(i=><polyline key={i} points={line.map(p=>X(p[0])+","+Y(p[i])).join(" ")}
          fill="none" stroke="#1474bd" strokeWidth={i===1?2:1} strokeDasharray={i===1?"":"4 3"}/>)}
      {dots.map(([x,y],i)=><circle key={i} cx={X(x)} cy={Y(y)} r="2.3" fill="#b65717">
        <title>{fmt(x)} h · {fmt(y)}</title></circle>)}
    </svg>
    <small>{residual?"Traço em 1 · referência exponencial": "Azul · ajuste MLE"}
      {bands?" · tracejado · IC pontual de Fisher (log)":""}
      {dots.length?" · pontos observados"+(g.stride>1?" (1 em "+g.stride+")":""):""}</small>
    <div>Tendência (H₀ β = 1) · p = {fmt(g.trend_p)}</div>
    <div>Cramér–von Mises · W² = {fmt(g.cvm)} · p = {fmt(g.cvm_p)}</div>
    <small>{g.cvm_p==null?"Teste disponível de 3 a 2.000 eventos interiores.":"Aderência condicional · 999 réplicas com reestimação de β."}</small>
    <GrowthSample/>
  </section>;
}
