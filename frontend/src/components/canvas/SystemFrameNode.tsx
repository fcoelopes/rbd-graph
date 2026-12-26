import { useState } from "react";
import { NodeResizer, type NodeProps } from "@xyflow/react";
import type { Gate } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function SystemFrameNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const [isMenuOpen, setIsMenuOpen] = useState(false);

  function addGate(type: Gate["type"]) {
    setIsMenuOpen(false);
    data.onAddGate?.(type);
  }

  return (
    <div className="system-frame-node">
      <NodeResizer
        isVisible={selected}
        minWidth={data.minWidth || 320}
        minHeight={data.minHeight || 180}
      />
      <div className="system-frame-label">
        <span>{data.subtitle}</span>
        <strong>{data.label}</strong>
        <button
          type="button"
          className="system-frame-add"
          aria-label={`Adicionar gate em ${data.label}`}
          title={`Adicionar gate em ${data.label}`}
          disabled={data.addGateDisabled}
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => {
            event.stopPropagation();
            setIsMenuOpen((current) => !current);
          }}
        >
          +
        </button>
        {isMenuOpen ? (
          <div
            className="system-frame-add-menu nodrag nowheel"
            role="menu"
            aria-label={`Tipo de gate para ${data.label}`}
            onPointerDown={(event) => event.stopPropagation()}
          >
            <button type="button" role="menuitem" onClick={() => addGate("series")}>Série</button>
            <button type="button" role="menuitem" onClick={() => addGate("parallel")}>Paralelo</button>
            <button type="button" role="menuitem" onClick={() => addGate("koon")}>Gate k/n</button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
