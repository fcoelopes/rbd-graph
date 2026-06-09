import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateFrameNode({ data }: NodeProps<RbdFlowNode>) {
  return (
    <div className="gate-frame-node">
      <Handle type="target" position={Position.Left} />
      <div className="gate-frame-label">
        <span>{data.subtitle}</span>
        <strong>{data.label}</strong>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
