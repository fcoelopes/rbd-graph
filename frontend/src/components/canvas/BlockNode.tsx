import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Box } from "lucide-react";
import { useMemo, useState } from "react";
import { useResultsStore } from "../../store/results";
import type { Block } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";
import { componentMetrics, formatPercent, statusLabel, toneFor } from "../panels/ResultsPanel";
import { blockReliabilityPreview } from "../../utils/block-reliability-preview";
import { BlockReliabilityTooltip, blockTooltipHeight, blockTooltipWidth } from "./BlockReliabilityTooltip";

export function BlockNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const block = data.entityType === "block" ? (data.raw as Block) : null;
  const { lastResult, lastSystem, basis } = useResultsStore();
  const result = lastSystem === block?.system && lastResult && typeof lastResult === "object" && !Array.isArray(lastResult)
    ? lastResult as Record<string, unknown>
    : null;
  const metric = block && result ? componentMetrics(result, basis).find((item) => item.name === block.name) : null;
  const preview = useMemo(() => block && result ? blockReliabilityPreview(result, block.name) : null,
    [block?.name, result]);
  const [tooltipPosition, setTooltipPosition] = useState<{ left: number; top: number } | null>(null);
  const tone = toneFor(metric?.value ?? null);
  const detail = metric?.detail ?? (block?.ttf.length ? `${block.ttf.length} registros TTF` : "TTF pendente");

  return (
    <div className={`rbd-node block-node score-${tone} ${selected ? "selected" : ""}`}
      onPointerEnter={(event) => {
        if (!preview || event.pointerType === "touch") return;
        const rect = event.currentTarget.getBoundingClientRect();
        const tooltipWidth = Math.min(blockTooltipWidth, window.innerWidth - 16);
        const left = rect.right + 12 + tooltipWidth <= window.innerWidth
          ? rect.right + 12 : rect.left - tooltipWidth - 12;
        setTooltipPosition({
          left: Math.max(8, Math.min(left, window.innerWidth - tooltipWidth - 8)),
          top: Math.max(8, Math.min(rect.top, window.innerHeight - blockTooltipHeight - 8)),
        });
      }}
      onPointerLeave={() => setTooltipPosition(null)}
      onPointerDown={() => setTooltipPosition(null)}>
      <Handle type="target" position={Position.Left} />
      <div className="node-title">
        <Box size={16} aria-hidden="true" />
        <span>{data.label}</span>
        {metric ? <span className="node-status">{statusLabel(tone)}</span> : null}
      </div>
      <div className="node-body">
        <div className="node-metric-row">
          <strong className="node-value">{metric ? `${metric.label} ${formatPercent(metric.value)}` : "—"}</strong>
          {metric?.ci !== null && metric?.ci !== undefined
            ? <small className="node-ci">CI {metric.ci.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}</small>
            : null}
        </div>
        <small className="node-model">{metric?.modelType ?? block?.model_type ?? "Ativo"}</small>
        <small className="node-detail">{detail}</small>
      </div>
      <Handle type="source" position={Position.Right} />
      {preview && tooltipPosition && <BlockReliabilityTooltip name={block?.name ?? data.label} preview={preview} {...tooltipPosition} />}
    </div>
  );
}
