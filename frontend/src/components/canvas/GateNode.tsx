import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateNode({ data, selected }: NodeProps<RbdFlowNode>) {
  return (
    <div className={`rbd-node gate-node ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="gate-label">{data.subtitle}</div>
      <div className="gate-name">{data.label}</div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
