export type Version={
  id:string; created:string; baseline:string|null; model:string; distribution:string;
  t:number; bx:number; scenario:string|null;
  variables:number;classified:number;actions:number;failures:number;censored:number;repairs:number;exposure:number|null;
  reliability:number|null;system_r:number|null;system_a:number|null;
  mttf:number|null;hazard:number|null;life:number|null;beta:number|null;
  rate:number|null;mttr:number|null;availability:number|null;
  birnbaum:number|null;criticality:number|null;
};
type Metric=Exclude<keyof Version,"id"|"created"|"model"|"distribution"|"baseline"|"scenario">;
const metrics:[Metric,string,boolean?][]=[
  ["t","Missão (h)"],["failures","Falhas"],["censored","Suspensões"],["repairs","Reparos"],
  ["classified","Falhas classificadas"],["actions","Falhas com ação"],["variables","Covariáveis"],
  ["exposure","Exposição (h)"],["reliability","R do bloco",true],["system_r","R do sistema",true],
  ["availability","A do bloco",true],["system_a","A do sistema",true],["mttf","MTTF (h)"],
  ["mttr","MTTR (h)"],["life","Vida Bx (h)"],["hazard","Taxa de falha (/h)"],
  ["beta","β Crow"],["rate","λ Crow"],["birnbaum","Birnbaum"],["criticality","Criticidade"],
];
const counts=["classified","actions","variables","failures","censored","repairs","exposure"];
const mission=["reliability","system_r","system_a","availability","hazard","birnbaum","criticality"];
export function comparison(a:Version,b:Version){
  const crow=a.model==="repairable_crow"&&a.model===b.model;
  return metrics.flatMap(([key,label,percent])=>{
    const x=a[key],y=b[key];
    if(x==null&&y==null)return [];
    const mismatch=!counts.includes(key)&&(a.model!==b.model||a.scenario!==b.scenario||
      (a.t!==b.t&&mission.includes(key)&&!(crow&&(key==="availability"||key==="hazard")))||
      (key==="rate"&&a.beta!==b.beta)||
      (key==="life"&&a.bx!==b.bx));
    if(key==="life"&&a.bx===b.bx)label="B"+a.bx+" (h)";
    if(crow&&key==="mttf")label="1/ρ (h)";
    if(crow&&key==="hazard")label="Intensidade (/h)";
    const delta=mismatch||x==null||y==null?null:y-x;
    return [{key,label,x,y,delta,percent,mismatch}];
  });
}
