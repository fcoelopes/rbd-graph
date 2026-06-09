import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { Gate } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const gate = data.raw as Gate;

  return (
    <div className={`rbd-node gate-node gate-${gate.type} ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="gate-header">
        <span>{gate.type}</span>
        <strong>{gate.type === "koon" ? `${gate.k}/n` : data.subtitle}</strong>
      </div>
      <div className="gate-diagram" aria-hidden="true">
        {gate.type === "parallel" ? (
          <>
            <span className="rail rail-top" />
            <span className="rail rail-bottom" />
          </>
        ) : (
          <span className="rail rail-center" />
        )}
        <span className="gate-box">{gate.type === "koon" ? `${gate.k}/n` : gate.type.slice(0, 1).toUpperCase()}</span>
      </div>
      <div className="gate-name">{data.label}</div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
