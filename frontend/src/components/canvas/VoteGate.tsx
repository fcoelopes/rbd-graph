import { Handle, Position } from "@xyflow/react";
import type { Gate } from "../../types/api";

type VoteGateProps = {
  gate: Gate;
  inputCount: number;
  selected?: boolean;
};

export function VoteGate({ gate, inputCount, selected = false }: VoteGateProps) {
  return (
    <div
      className={"vote-gate" + (selected ? " active" : "")}
      title={`Votação ${gate.k} de ${inputCount}: conecte os ramos à esquerda e ajuste k em Propriedades`}
      aria-label={`Gate ${gate.name}: votação ${gate.k} de ${inputCount}`}
    >
      <Handle type="target" position={Position.Left} />
      <div className="vote-gate-circle">
        <strong>{gate.k}/{inputCount}</strong>
        <span>{gate.name}</span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
