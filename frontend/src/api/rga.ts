import { api } from "./client";

export const modes = {goal:"Meta de MTBF", duane:"Duane", slope:"Mudança de inclinação", gaps:"Lacunas"};
export type Mode = keyof typeof modes;
type Model = {beta:number; scale:number; mtbf:number; count:number};
type Goal = {target:number; demonstrated:boolean; lower:number; frozen:boolean;
  crossing:number|null; remaining:number|null; status:"met"|"projected"|"unreachable"|"overflow"};
type Duane = {b:number; alpha:number; r2:number|null; cumulative:number; instantaneous:number|null; points:number[][]};
type Slope = {change:number; before:Model; after:Model; n1:number; n2:number};
type Gaps = {model:Model; retained:number; excluded:number; observed_hours:number;
  missing:{start:number;end:number;expected:number}[]};
export type Results = {baseline:Model; n:number; end:number} & (
  {mode:"goal"; result:Goal} | {mode:"duane"; result:Duane} |
  {mode:"slope"; result:Slope} | {mode:"gaps"; result:Gaps}
);

export async function study(input: {mode:Mode; events:number[]; end:number|null;
  target?:number; confidence?:number; frozen?:boolean; change?:number; gaps?:number[][]}) {
  return (await api.post<Results>("/systems/analysis/rga",input)).data;
}
