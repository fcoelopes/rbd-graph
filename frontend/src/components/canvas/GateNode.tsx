import { useState } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { Gate } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const gate = data.raw as Gate;
  const [menu, setMenu] = useState<"branch" | "next" | null>(null);

  return (
    <div className={`rbd-node gate-node gate-${gate.type} ${selected ? "selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="gate-header">
        <span>{gate.type === "series" ? "Série" : gate.type === "parallel" ? "Paralelo" : "Votação"}</span>
        {gate.type === "koon" && <strong>{gate.k}/n</strong>}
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
      <div className="gate-actions nodrag">
        <button type="button" disabled={data.addBlockDisabled} onClick={(event) => {
          event.stopPropagation();
          data.onAddBlock?.(gate);
        }}>+ Bloco</button>
        {(gate.type === "parallel" || gate.type === "koon") && (
          <button type="button" disabled={data.addGateDisabled} onClick={(event) => {
            event.stopPropagation();
            setMenu(menu === "branch" ? null : "branch");
          }}>+ Ramo</button>
        )}
        {data.addGateSide && <button type="button" disabled={data.addGateDisabled} onClick={(event) => {
          event.stopPropagation();
          setMenu(menu === "next" ? null : "next");
        }}>+ Etapa</button>}
      </div>
      {menu && <div className="gate-actions-menu nodrag nowheel" role="menu">
        {(["series", "parallel", "koon"] as const).map((type) =>
          <button key={type} type="button" role="menuitem" onClick={(event) => {
            event.stopPropagation();
            if (menu === "branch") data.onAddGateToGate?.(gate, type);
            else data.onAddGateFromGate?.(gate, type);
            setMenu(null);
          }}>{type === "koon" ? "k/n" : type === "series" ? "Série" : "Paralelo"}</button>)}
      </div>}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
