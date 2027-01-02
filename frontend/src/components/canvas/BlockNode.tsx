import type {ConditionalResult} from "../panels/OperatingScenario";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Box } from "lucide-react";
import { useResultsStore } from "../../store/results";
import type { Block } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";
import { componentMetrics, formatPercent, statusLabel, toneFor } from "../panels/ResultsPanel";

export function BlockNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const block = data.entityType === "block" ? (data.raw as Block) : null;
  const { lastResult, lastSystem, basis, lastType } = useResultsStore();
  const result = lastSystem === block?.system && lastResult && typeof lastResult === "object" && !Array.isArray(lastResult)
    ? lastResult as Record<string, unknown>
    : null;
  const metric = block && result ? componentMetrics(result, basis).find((item) => item.name === block.name) : null;
  const operating=block&&lastType==="conditional"&&result?.profiles?result as unknown as ConditionalResult:null;
  const row=block?operating?.components[block.name]:undefined;
  const applied=block?operating?.profiles[block.name]:undefined;
  const av=basis==="availability"&&operating?.availability!=null;
  const pair=av?row?.availability_importance:row?.reliability_importance;
  const score=row?(av?row.availability:row.R):metric?.value;
  const tone = toneFor(score ?? null);
  const crow = block?.model_type==="repairable_crow";
  const fit = metric?.crow;
  const hours = (v:number) => v.toLocaleString("pt-BR",{maximumFractionDigits:2})+" h";
  const age = fit?.age ?? block?.observation_end ?? block?.ttf.reduce((a,v)=>a+v,0) ?? 0;
  const mission = typeof result?.t==="number" ? hours(result.t) : null;
  const detail = metric?.detail ?? (block?.ttf.length ? `${block.ttf.length} registros TTF` : "TTF pendente");

  return (
    <div className={`rbd-node block-node score-${tone} ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-title" title={data.label}>
        <Box size={16} aria-hidden="true" />
        <span>{data.label}</span>
        {row||metric ? <span className="node-status">{statusLabel(tone)}</span> : null}
      </div>
      <div className="node-body">
        <div className="node-metric-row">
          <strong className="node-value">{row&&score!=null?(av?"A ":"R ")+formatPercent(score):metric ? `${metric.label} ${formatPercent(metric.value)}` : "—"}</strong>
          {pair?<small className="node-ci">CI {pair.criticality.toLocaleString("pt-BR",{maximumSignificantDigits:4})}</small>:crow && fit && mission && metric?.label==="R"
            ? <small className="node-ci">Missão {mission}</small>
            : metric?.ci !== null && metric?.ci !== undefined
            ? <small className="node-ci">CI {metric.ci.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}</small>
            : null}
        </div>
        {row?<><small className="node-model">{applied?"Perfil · "+applied.model.toUpperCase():"Cenário · modelo original"}</small>
          <small className="node-detail">Birnbaum {pair?.birnbaum.toLocaleString("pt-BR",{maximumSignificantDigits:4})}</small>
        </>:crow && (!metric || fit) ? <>
          <small className="node-model">Crow-AMSAA · {block.crow_scenario==="rga_frozen"
            ? "RGA · ρ fixa" : block.crow_scenario==="rga_continued"
            ? "RGA · continuidade" : fit?.trend || "NHPP"}</small>
          <small className="node-model">{block.ttf.length} falhas · {hours(age)} de exposição</small>
          {fit && <small className="node-detail" title={detail}>
            {fit.beta!=null && "β "+fit.beta.toLocaleString("pt-BR",{maximumFractionDigits:4})}
            {fit.mtbf!=null && " · MTBF inst. "+hours(fit.mtbf)}
            {fit.mttr!=null && " · MTTR "+hours(fit.mttr)}
          </small>}
        </> : <>
          <small className="node-model">{crow?"Crow-AMSAA":metric?.modelType ?? block?.model_type ?? "Ativo"}</small>
          <small className="node-detail" title={detail}>{detail}</small>
        </>}
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
