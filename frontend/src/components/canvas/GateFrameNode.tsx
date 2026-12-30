import { useState } from "react";
import { Handle, NodeResizer, Position, type NodeProps } from "@xyflow/react";
import type { Gate } from "../../types/api";
import type { RbdFlowNode } from "../../utils/graph-to-flow";

export function GateFrameNode({ data, selected }: NodeProps<RbdFlowNode>) {
  const gate = data.raw as Gate;
  const [isGateMenuOpen, setIsGateMenuOpen] = useState(false);
  const [isBranchMenuOpen, setIsBranchMenuOpen] = useState(false);
  const addGateSide = data.addGateSide === undefined ? "right" : data.addGateSide;

  function addGate(type: Gate["type"]) {
    setIsGateMenuOpen(false);
    data.onAddGateFromGate?.(gate, type);
  }

  function addBranch(type: Gate["type"]) {
    setIsBranchMenuOpen(false);
    data.onAddGateToGate?.(gate, type);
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
        {(gate.type === "parallel" || gate.type === "koon") && (
          <div className="gate-frame-branch-control nodrag">
            <button
              type="button"
              className="gate-frame-branch-add"
              aria-label={`Adicionar ramo em ${data.label}`}
              aria-haspopup="menu"
              aria-expanded={isBranchMenuOpen}
              title={`Adicionar um gate dentro de ${data.label}, como ramo paralelo`}
              disabled={data.addGateDisabled}
              onPointerDown={(event) => event.stopPropagation()}
              onClick={(event) => {
                event.stopPropagation();
                setIsGateMenuOpen(false);
                setIsBranchMenuOpen((current) => !current);
              }}
            >
              + Ramo
            </button>
            {isBranchMenuOpen && (
              <div
                className="gate-frame-branch-menu nodrag nowheel"
                role="menu"
                aria-label={`Tipo do novo ramo em ${data.label}`}
                onPointerDown={(event) => event.stopPropagation()}
              >
                <span className="gate-frame-menu-caption">Dentro de {data.label}</span>
                <button type="button" role="menuitem" onClick={(event) => { event.stopPropagation(); addBranch("series"); }}>Ramo com gate série</button>
                <button type="button" role="menuitem" onClick={(event) => { event.stopPropagation(); addBranch("parallel"); }}>Ramo com gate paralelo</button>
                <button type="button" role="menuitem" onClick={(event) => { event.stopPropagation(); addBranch("koon"); }}>Ramo com gate k/n</button>
              </div>
            )}
          </div>
        )}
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
        aria-label={`Adicionar etapa seguinte após ${data.label}`}
        title={`Adicionar etapa seguinte em série após ${data.label}`}
        disabled={data.addGateDisabled}
        onPointerDown={(event) => event.stopPropagation()}
        onClick={(event) => {
          event.stopPropagation();
          setIsBranchMenuOpen(false);
          setIsGateMenuOpen((current) => !current);
        }}
      >
        +
      </button> : null}
      {isGateMenuOpen && addGateSide ? (
        <div
          className={`gate-frame-output-menu gate-frame-output-menu-${addGateSide} nodrag nowheel`}
          role="menu"
          aria-label={`Tipo da próxima etapa após ${data.label}`}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <span className="gate-frame-menu-caption">Depois de {data.label} · em série</span>
          <button type="button" role="menuitem" onClick={() => addGate("series")}>Gate série</button>
          <button type="button" role="menuitem" onClick={() => addGate("parallel")}>Gate paralelo</button>
          <button type="button" role="menuitem" onClick={() => addGate("koon")}>Gate k/n</button>
        </div>
      ) : null}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
