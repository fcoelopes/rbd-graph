import { Handle, Position, type NodeProps } from "@xyflow/react";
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
      <div className="node-title">{data.label}</div>
      <div className="node-body">
        <span>{data.subtitle}</span>
        {metric ? (
          <>
            <strong>{metric.label} {formatPercent(metric.value)}</strong>
          </>
        ) : (
          <>
            <span>TTF {block ? block.ttf.length : 0}</span>
            <span>Repair {block ? block.repair_times.length : 0}</span>
          </>
        )}
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function blockMetric(result: unknown, blockName: string) {
  const data = asRecord(result);
  const nr = asArray(data.blocks_nr).map(asRecord).find((item) => item.name === blockName);
  if (nr) {
    const value = numberValue(nr.R_t) ?? 0;
    return {
      label: "R",
      value,
    };
  }

  const repairable = asArray(data.blocks_r).map(asRecord).find((item) => item.name === blockName);
  if (repairable) {
    const metrics = asRecord(repairable.metrics);
    const value = numberValue(metrics.availability) ?? 0;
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
