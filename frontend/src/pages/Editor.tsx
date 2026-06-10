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
  const { lastResult, setResult } = useResultsStore();
  const [nodes, setNodes, onNodesChange] = useNodesState<RbdFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node<RbdNodeData> | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [topologyWarning, setTopologyWarning] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  const selectedEntity = selectedNode?.data.raw;
  const selectedBlock = selectedNode?.data.entityType === "block" ? (selectedEntity as Block) : null;
  const selectedGate = selectedNode?.data.entityType === "gate" ? (selectedEntity as Gate) : null;
  const blockCount = nodes.filter((node) => node.data.entityType === "block").length;
  const gateCount = nodes.filter((node) => node.data.entityType === "gate").length;
  const reliability = reliabilityFromResult(lastResult);

  const loadEditor = useCallback(async () => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      let topologyWarningMessage = "";
      const [blocks, gates, canvas, topology] = await Promise.all([
        listBlocks(system),
        listGates(system),
        getCanvas(system),
        getTopology(system).catch((err) => {
          topologyWarningMessage = getErrorMessage(err);
          return null;
        }),
      ]);
      const flow = graphToFlow(blocks, gates, canvas, topology);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      setTopologyWarning(topologyWarningMessage);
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

        <section className="study-strip" aria-label="Contexto do estudo">
          <div className="study-title">
            <span className="study-badge">RBD</span>
            <div>
              <p className="eyebrow">alocacao de confiabilidade</p>
              <h2>{system}</h2>
            </div>
          </div>
          <div className="study-metrics">
            <Metric label="R atual" value={reliability} tone={reliability === "-" ? "muted" : "normal"} />
            <Metric label="R meta" value="95,00%" tone="target" />
            <Metric label="Horizonte" value="1.000 h" tone="normal" />
            <Metric label="Topologia" value={`${blockCount} blocos / ${gateCount} gates`} tone="muted" />
          </div>
        </section>

        {error && <p className="form-error editor-message">{error}</p>}
        {topologyWarning && !error && <p className="warning-message editor-message">{topologyWarning}</p>}
        {status && !error && <p className="status-message editor-message">{status}</p>}

        <div className="flow-shell">
          {isBusy && <div className="canvas-state-pill">Carregando canvas...</div>}
          {!isBusy && nodes.length === 0 && (
            <div className="canvas-empty-state">
              <p className="eyebrow">canvas vazio</p>
              <h2>Nenhum bloco ou gate neste sistema</h2>
              <p>Crie a topologia pela CLI por enquanto; a edicao visual entra na proxima fase.</p>
            </div>
          )}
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

function Metric({ label, value, tone }: { label: string; value: string; tone: "normal" | "muted" | "target" }) {
  return (
    <div className={`metric-card metric-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function reliabilityFromResult(result: unknown) {
  if (!result || typeof result !== "object") return "-";
  const data = result as Record<string, unknown>;
  const value = data.R_sistema ?? data.R ?? (data.metrics as Record<string, unknown> | undefined)?.value;
  return typeof value === "number" ? `${(value * 100).toFixed(2).replace(".", ",")}%` : "-";
}
