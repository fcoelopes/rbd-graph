import {parseStudy} from "./survivalData";
export function recurrentCSV(input:string,mission:number){
  const data=parseStudy(input,mission);
  if(!data.rows[0]?.subject)throw Error("Informe id, início, fim, evento e covariáveis.");
  return {...data,units:[...new Set(data.rows.map(r=>r.subject!))]};
}
export function fleetExample(){
  const times=[[4,18,32],[9,20],[6,27,34],[12,24],[10,17,38],[8,29],[16,35],[7,26,39],[11,23],[14,30]];
  const lines=["id;inicio;fim;evento;carga"];
  times.forEach((events,i)=>{
    let start=0;
    [...events,40].forEach((t,j)=>{
      const stop=t<40?t+(i+1)*(j+1)/100:t;
      lines.push(["M"+(i+1),start,stop,Number(t<40),1+(i+2*j)%4].join(";"));
      start=stop;
    });
  });
  return lines.join("\n");
}
