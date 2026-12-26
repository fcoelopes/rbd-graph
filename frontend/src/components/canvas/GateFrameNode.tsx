import { useState } from "react";
import { Handle, NodeResizer, Position, type NodeProps } from "@xyflow/react";
import type { Gate } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateFrameNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const gate = data.raw as Gate;
  const [isGateMenuOpen, setIsGateMenuOpen] = useState(false);
  const addGateSide = data.addGateSide === undefined ? "right" : data.addGateSide;

  function addGate(type: Gate["type"]) {
    setIsGateMenuOpen(false);
    data.onAddGateFromGate?.(gate, type);
  }

  return (
    <div className="gate-frame-node">
      <NodeResizer
        isVisible={selected}
        minWidth={data.minWidth || 240}
        minHeight={data.minHeight || 126}
      />
      <Handle type="target" position={Position.Left} />
      <div className="gate-frame-label">
        <span>{data.subtitle}</span>
        <strong>{data.label}</strong>
        <button
          type="button"
          className="gate-frame-add"
          aria-label={`Adicionar bloco em ${data.label}`}
          title={`Adicionar bloco em ${data.label}`}
          disabled={data.addBlockDisabled}
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => {
            event.stopPropagation();
            data.onAddBlock?.(gate);
          }}
        >
          +
        </button>
      </div>
      {addGateSide ? <button
        type="button"
        className={`gate-frame-output-add gate-frame-output-add-${addGateSide} nodrag`}
        aria-label={`Adicionar gate na saída de ${data.label}`}
        title={`Adicionar gate na saída de ${data.label}`}
        disabled={data.addGateDisabled}
        onPointerDown={(event) => event.stopPropagation()}
        onClick={(event) => {
          event.stopPropagation();
          setIsGateMenuOpen((current) => !current);
        }}
      >
        +
      </button> : null}
      {isGateMenuOpen && addGateSide ? (
        <div
          className={`gate-frame-output-menu gate-frame-output-menu-${addGateSide} nodrag nowheel`}
          role="menu"
          aria-label={`Tipo de gate na saída de ${data.label}`}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <button type="button" role="menuitem" onClick={() => addGate("series")}>Série</button>
          <button type="button" role="menuitem" onClick={() => addGate("parallel")}>Paralelo</button>
          <button type="button" role="menuitem" onClick={() => addGate("koon")}>Gate k/n</button>
        </div>
      ) : null}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
