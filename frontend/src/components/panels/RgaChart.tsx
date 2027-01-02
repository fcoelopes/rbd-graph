import type { Results } from "../../api/rga";

const teal="#007f75", blue="#2563b7", orange="#bb540e";
const tick=(x:number)=>x.toLocaleString("pt-BR",{maximumSignificantDigits:3});
type Line={name:string; color:string; points:number[][]; dashed?:boolean};

export function RgaChart({data,events}:{data:Results;events:number[]}) {
  const {end,baseline}=data;
  const log=data.mode==="duane";
  const lines:Line[]=[];
  let dots:number[][]=[], title="", limit=end, marker:number|undefined;
  const first=events[0];
  function curve(name:string,color:string,from:number,to:number,fn:(x:number)=>number,dashed=false) {
    const points=Array.from({length:101},(_,i)=>{
      const x=log?Math.exp(Math.log(from)+(Math.log(to)-Math.log(from))*i/100):from+(to-from)*i/100;
      return [x,fn(x)];
    });
    lines.push({name,color,points,dashed});
  }
  if(data.mode==="goal"){
    title="MTBF instantâneo (h)";
    const g=data.result;
    limit=Math.min(5*end,Math.max(end*1.25,g.crossing??0));
    marker=end;
    const mtbf=(x:number)=>baseline.mtbf*(x/end)**(1-baseline.beta);
    curve("Histórico",blue,first,end,mtbf);
    curve("Projeção",teal,end,limit,g.frozen?()=>baseline.mtbf:mtbf,true);
    curve("Meta",orange,0,limit,()=>g.target,true);
  } else if(data.mode==="duane"){
    title="MTBF acumulado (h) · log–log";
    dots=data.result.points;
    const {b,alpha}=data.result;
    curve("Duane",teal,first,end,x=>b*x**alpha);
    curve("Crow",blue,first,end,x=>end/baseline.count*(x/end)**(1-baseline.beta),true);
  } else if(data.mode==="slope"){
    title="Falhas acumuladas";
    const {change,before,after}=data.result;
    marker=change;
    curve("Antes",blue,0,change,x=>before.count*(x/change)**before.beta);
    curve("Depois",teal,change,end,x=>after.count*(x/end)**after.beta);
    const stride=Math.ceil(events.length/500);
    dots=events.flatMap((x,i)=>i%stride===0||i===events.length-1?[[x,i+1]]:[]);
  } else {
    title="Intensidade de falhas (/h)";
    const {model}=data.result;
    curve("Sem exclusão",blue,first,end,x=>(x/end)**(baseline.beta-1)/baseline.mtbf,true);
    curve("Com lacunas",teal,first,end,x=>(x/end)**(model.beta-1)/model.mtbf);
  }
  const ys=[...dots,...lines.flatMap(l=>l.points)].map(p=>p[1]);
  if(ys.some(y=>!Number.isFinite(y)||(log&&y<=0)))return <p>Escala fora do intervalo do gráfico.</p>;
  const trans=log?Math.log:(x:number)=>x;
  const inv=log?Math.exp:(x:number)=>x;
  const left=trans(log?first:0), right=trans(limit);
  const low=log?trans(Math.min(...ys))-.06:0, high=trans(Math.max(...ys))+(log ? .06 : Math.max(...ys)*.07);
  const X=(x:number)=>65+480*(trans(x)-left)/(right-left);
  const Y=(y:number)=>188-163*(trans(y)-low)/(high-low);
  return <figure>
    <figcaption>{title}</figcaption>
    <svg viewBox="0 0 580 230" role="img" aria-label={title}>
      {data.mode==="gaps"&&data.result.missing.map(g=><rect key={g.start} x={X(g.start)} y={25}
        width={X(g.end)-X(g.start)} height={163} fill="#ffedd5"><title>{tick(g.start)}–{tick(g.end)} h</title></rect>)}
      {[0,.25,.5,.75,1].map(q=><g key={q}>
        <path d={'M65 '+(188-163*q)+' h480'} stroke="#dce5ee"/>
        <text x={58} y={192-163*q} textAnchor="end">{tick(inv(low+q*(high-low)))}</text>
        <text x={65+480*q} y={205} textAnchor="middle">{tick(inv(left+q*(right-left)))}</text>
      </g>)}
      {marker!=null&&<path d={'M'+X(marker)+' 25 v163'} stroke="#61738a" strokeDasharray="3 3"/>}
      {lines.map(l=><polyline key={l.name} fill="none" stroke={l.color} strokeWidth={2.4}
        strokeDasharray={l.dashed?"6 4":undefined} points={l.points.map(([x,y])=>X(x)+","+Y(y)).join(" ")}/>)}
      {dots.map(([x,y],i)=><circle key={i} cx={X(x)} cy={Y(y)} r={2.6} fill={orange}>
        <title>{tick(x)} h · {tick(y)}</title></circle>)}
      <text x={305} y={225} textAnchor="middle">Exposição acumulada (h)</text>
    </svg>
    <div className="rga-legend">{lines.map(l=><span key={l.name} style={{color:l.color}}>{l.dashed?"┄":"━"} {l.name}</span>)}
      {dots.length>0&&<span style={{color:orange}}>● Observado</span>}
      {marker!=null&&<span>┊ {tick(marker)} h</span>}
      {data.mode==="gaps"&&<span style={{color:orange}}>▧ Lacuna</span>}
    </div>
  </figure>;
}
