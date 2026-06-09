import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { Block } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function BlockNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const block = data.entityType === "block" ? (data.raw as Block) : null;

  return (
    <div className={`rbd-node block-node ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-title">{data.label}</div>
      <div className="node-body">
        <span>{data.subtitle}</span>
        <span>TTF {block ? block.ttf.length : 0}</span>
        <span>Repair {block ? block.repair_times.length : 0}</span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
