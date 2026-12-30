import { useRef, useState } from "react";
import { Background, Controls, Handle, Position, ReactFlow, ReactFlowProvider, type NodeProps } from "@xyflow/react";
import { BlockNode } from "./BlockNode";
import { SystemRefNode } from "./SystemRefNode";
import { VoteGate } from "./VoteGate";
import type { Block, Gate, SystemTopology } from "../../types/api";
import { graphToFlow, type RbdFlowNode } from "../../utils/graph-to-flow";

function CompactGate({ data }: NodeProps<RbdFlowNode>) {
  const gate = data.raw as Gate;
  const count = data.inputCount ?? 0;
  if (gate.type === "koon") return <VoteGate gate={gate} inputCount={count} />;
  const label = gate.type === "parallel" ? "Paralelo" : "Série vazia";
  return (
    <div className="compact-gate" title={data.label}>
      <Handle type="target" position={Position.Left} />
      <strong>{label}</strong>
      <span>{data.label}</span>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const types = { block: BlockNode, gate: CompactGate, systemRef: SystemRefNode };

export function CompactDiagram({ system, nodes, topology }: {
  system: string; nodes: RbdFlowNode[]; topology: SystemTopology;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [flow, setFlow] = useState<ReturnType<typeof graphToFlow> | null>(null);
  function open() {
    const blocks = nodes.filter(n => n.data.entityType === "block").map(n => n.data.raw as Block);
    const gates = nodes.filter(n => n.data.entityType === "gate").map(n => n.data.raw as Gate);
    setFlow(graphToFlow(system, blocks, gates, undefined, topology, "compact"));
    dialog.current?.showModal();
  }
  return <>
    <button type="button" className="compact-button" onClick={open}>Ver RBD</button>
    <dialog className="compact-dialog" aria-label="RBD compacto" ref={dialog} onClose={() => setFlow(null)}>
      <div className="compact-bar">
        <strong>{system} · Topologia carregada</strong>
        <button type="button" className="compact-button" onClick={() => dialog.current?.close()}>Voltar ao editor</button>
      </div>
      {flow && <ReactFlowProvider>
        <ReactFlow nodes={flow.nodes} edges={flow.edges} nodeTypes={types}
          nodesConnectable={false} nodesDraggable={false} elementsSelectable={false}
          deleteKeyCode={null} minZoom={0.05} fitView fitViewOptions={{padding: 0.12, maxZoom: 1.25}}>
          <Background gap={19} color="#bdcce0" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </ReactFlowProvider>}
    </dialog>
  </>;
}
