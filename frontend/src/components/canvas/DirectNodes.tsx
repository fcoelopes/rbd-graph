import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { RbdFlowNode } from "../../utils/graph-to-flow";
import { start } from "../../utils/direct-flow";
import type { Gate } from "../../types/api";

export function Terminal({id,data}:NodeProps<RbdFlowNode>) {
  return <div className="direct-terminal">{data.label}
    <Handle type={id===start?"source":"target"} position={id===start?Position.Right:Position.Left}/>
  </div>;
}

export function Join({data,selected}:NodeProps<RbdFlowNode>) {
  const gate=data.raw as Gate;
  return <div className={"compact-gate"+(selected?" active":"")}>
    <Handle type="target" position={Position.Left}/>
    <strong>{gate.type==="koon" ? gate.k+" de "+data.inputCount : gate.type==="series"?"Série":"Paralelo"}</strong>
    <span title={data.label}>{data.label}</span>
    <Handle type="source" position={Position.Right}/>
  </div>;
}

export function Junction({selected}:NodeProps<RbdFlowNode>) {
  return <div className={"direct-junction"+(selected ? " active" : "")} title="Junção: una os ramos à esquerda e conecte os próximos blocos à direita" aria-label="Junção de ramos">
    <Handle type="target" position={Position.Left}/>
    <Handle type="source" position={Position.Right}/>
  </div>;
}
