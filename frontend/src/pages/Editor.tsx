import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  useReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeTypes,
} from "@xyflow/react";
import { listBlocks } from "../api/blocks";
import { getCanvas, saveCanvas } from "../api/canvas";
import { getErrorMessage } from "../api/client";
import { listGates } from "../api/gates";
import { getSummary, runCalc } from "../api/analysis";
import { getTopology } from "../api/topology";
import { BlockNode } from "../components/canvas/BlockNode";
import { CanvasToolbar } from "../components/canvas/CanvasToolbar";
import { GateFrameNode } from "../components/canvas/GateFrameNode";
import { GateNode } from "../components/canvas/GateNode";
import { Palette } from "../components/canvas/Palette";
import { BlockProperties } from "../components/panels/BlockProperties";
import { GateProperties } from "../components/panels/GateProperties";
import { ResultsPanel } from "../components/panels/ResultsPanel";
import { useResultsStore } from "../store/results";
import type { Block, Gate } from "../types/api";
import { flowToCanvas } from "../utils/flow-to-canvas";
import { graphToFlow, type RbdFlowNode, type RbdNodeData } from "../utils/graph-to-flow";

const nodeTypes: NodeTypes = {
  block: BlockNode,
  gate: GateNode,
  gateFrame: GateFrameNode,
};

export function Editor() {
  return (
    <ReactFlowProvider>
      <EditorContent />
    </ReactFlowProvider>
  );
}

function EditorContent() {
  const { id = "" } = useParams();
  const system = decodeURIComponent(id);
  const reactFlow = useReactFlow<RbdFlowNode, Edge>();
  const setResult = useResultsStore((state) => state.setResult);
  const [nodes, setNodes, onNodesChange] = useNodesState<RbdFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node<RbdNodeData> | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  const selectedEntity = selectedNode?.data.raw;
  const selectedBlock = selectedNode?.data.entityType === "block" ? (selectedEntity as Block) : null;
  const selectedGate = selectedNode?.data.entityType === "gate" ? (selectedEntity as Gate) : null;

  const loadEditor = useCallback(async () => {
    setError("");
    setIsBusy(true);
    try {
      const [blocks, gates, canvas, topology] = await Promise.all([
        listBlocks(system),
        listGates(system),
        getCanvas(system),
        getTopology(system).catch(() => null),
      ]);
      const flow = graphToFlow(blocks, gates, canvas, topology);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      setStatus("Sistema carregado.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [setEdges, setNodes, system]);

  useEffect(() => {
    if (system) void loadEditor();
  }, [loadEditor, system]);

  async function handleSave() {
    setError("");
    setIsBusy(true);
    try {
      const viewport = reactFlow.getViewport();
      const payload = flowToCanvas(nodes, edges, viewport);
      await saveCanvas(system, payload);
      setStatus("Layout salvo.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleCalc() {
    await runAnalysis("calc", () => runCalc(system, 1000, 10));
  }

  async function handleSummary() {
    await runAnalysis("summary", () => getSummary(system, 1000));
  }

  async function runAnalysis(type: string, action: () => Promise<unknown>) {
    setError("");
    setIsBusy(true);
    try {
      const result = await action();
      setResult(type, result);
      setStatus(`${type} executado em t=1000 h.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  const defaultViewport = useMemo(() => ({ x: 0, y: 0, zoom: 1 }), []);

  return (
    <main className="editor-page">
      <Palette />

      <section className="editor-main">
        <header className="editor-header">
          <div>
            <Link to="/" className="breadcrumb">Sistemas</Link>
            <h1>{system}</h1>
          </div>
          <CanvasToolbar onSave={handleSave} onCalc={handleCalc} onSummary={handleSummary} isBusy={isBusy} />
        </header>

        {error && <p className="form-error editor-message">{error}</p>}
        {status && !error && <p className="status-message editor-message">{status}</p>}

        <div className="flow-shell">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={(_, node) => setSelectedNode(node)}
            onPaneClick={() => setSelectedNode(null)}
            defaultViewport={defaultViewport}
            fitView
          >
            <Background />
            <Controls />
            <MiniMap pannable zoomable />
          </ReactFlow>
        </div>
      </section>

      <aside className="right-panel">
        {selectedBlock ? <BlockProperties block={selectedBlock} /> : null}
        {selectedGate ? <GateProperties gate={selectedGate} /> : null}
        {!selectedEntity ? <ResultsPanel /> : null}
      </aside>
    </main>
  );
}
