import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Box } from "lucide-react";
import { useResultsStore } from "../../store/results";
import type { Block } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function BlockNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const block = data.entityType === "block" ? (data.raw as Block) : null;
  const { lastResult } = useResultsStore();
  const metric = block ? blockMetric(lastResult, block.name) : null;
  const tone = metric ? toneFor(metric.value) : "neutral";

  return (
    <div className={`rbd-node block-node node-score-${tone} ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-title" title={data.label}><Box size={16} aria-hidden="true" /><span>{data.label}</span></div>
      <div className="node-body">
        <strong className="node-value">{metric ? formatPercent(metric.value) : "—"}</strong>
        <small className="node-detail">{metric
          ? (metric.label === "A" ? "Disponibilidade" : "Confiabilidade")
          : block?.ttf.length ? `${block.ttf.length} registros TTF` : "TTF pendente"}</small>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function blockMetric(result: unknown, blockName: string) {
  const data = asRecord(result);
  const nr = asArray(data.blocks_nr).map(asRecord).find((item) => item.name === blockName);
  if (nr) {
    const value = numberValue(nr.R_t);
    if (value === null) return null;
    return {
      label: "R",
      value,
    };
  }

  const repairable = asArray(data.blocks_r).map(asRecord).find((item) => item.name === blockName);
  if (repairable) {
    const metrics = asRecord(repairable.metrics);
    const value = numberValue(metrics.availability);
    if (value === null) return null;
    return {
      label: "A",
      value,
    };
  }

  return null;
}

function toneFor(value: number) {
  if (value >= 0.9) return "good";
  if (value >= 0.7) return "warn";
  return "bad";
}

function formatPercent(value: number) {
  return `${(value * 100).toFixed(1).replace(".", ",")}%`;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}
