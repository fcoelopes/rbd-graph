import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function SystemRefNode({ data, selected }: NodeProps<RbdFlowNode>) {
  return (
    <div className={`rbd-node system-ref-node ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-title">{data.label}</div>
      <div className="node-body">
        <span>{data.subtitle}</span>
        <strong>Uniao</strong>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
