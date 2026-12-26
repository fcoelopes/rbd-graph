import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  useReactFlow,
  ReactFlowProvider,
  type Connection,
  type Edge,
  type Node,
  type NodeTypes,
} from "@xyflow/react";
import { connectBlockToGate, createBlock, deleteBlock, listBlocks } from "../api/blocks";
import { getCanvas, saveCanvas } from "../api/canvas";
import { getErrorMessage } from "../api/client";
import { connectGateToGate, connectGateToSystem, createGate, deleteGate, insertGateAfter, listGates } from "../api/gates";
import { downloadReport, getSummary, runCalc, runSimulation, type SimulationParams } from "../api/analysis";
import { getTopology } from "../api/topology";
import { connectSystemToGate } from "../api/system-composition";
import { listSystems, updateSystem } from "../api/systems";
import { BlockNode } from "../components/canvas/BlockNode";
import { CanvasToolbar } from "../components/canvas/CanvasToolbar";
import { GateFrameNode } from "../components/canvas/GateFrameNode";
import { GateNode } from "../components/canvas/GateNode";
import { Palette, type PaletteItemKind } from "../components/canvas/Palette";
import { SystemFrameNode } from "../components/canvas/SystemFrameNode";
import { SystemRefNode } from "../components/canvas/SystemRefNode";
import { BlockProperties } from "../components/panels/BlockProperties";
import { GateProperties } from "../components/panels/GateProperties";
import { ResultsPanel } from "../components/panels/ResultsPanel";
import { RamSimulationDialog } from "../components/panels/RamSimulationDialog";
import { useResultsStore } from "../store/results";
import type { Block, Gate, System } from "../types/api";
import { flowToCanvas } from "../utils/flow-to-canvas";
import { graphToFlow, type RbdFlowNode, type RbdNodeData } from "../utils/graph-to-flow";

const nodeTypes: NodeTypes = {
  block: BlockNode,
  gate: GateNode,
  gateFrame: GateFrameNode,
  systemFrame: SystemFrameNode,
  systemRef: SystemRefNode,
};

export function Editor() {
  return (
    <ReactFlowProvider>
      <EditorContent />
    </ReactFlowProvider>
  );
}

function EditorContent() {
  const navigate = useNavigate();
  const { id = "" } = useParams();
  const system = decodeURIComponent(id);
  const reactFlow = useReactFlow<RbdFlowNode, Edge>();
  const flowShellRef = useRef<HTMLDivElement | null>(null);
  const { setResult, clear: clearResults } = useResultsStore();
  const analysisGenerationRef = useRef(0);
  const loadGenerationRef = useRef(0);
  const [nodes, setNodes, onNodesChange] = useNodesState<RbdFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node<RbdNodeData> | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [topologyWarning, setTopologyWarning] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [analysisTime, setAnalysisTime] = useState("");
  const [isPaletteOpen, setIsPaletteOpen] = useState(true);
  const [isRamDialogOpen, setIsRamDialogOpen] = useState(false);
  const [isSaveDialogOpen, setIsSaveDialogOpen] = useState(false);
  const [saveSystemName, setSaveSystemName] = useState(system);
  const [lastRamParams, setLastRamParams] = useState<SimulationParams | null>(null);
  const [systemInsert, setSystemInsert] = useState<{
    position: { x: number; y: number };
    targetGateName: string | null;
  } | null>(null);
  const [systemOptions, setSystemOptions] = useState<System[]>([]);
  const [selectedChildSystem, setSelectedChildSystem] = useState("");

  const selectedEntity = selectedNode?.data.entityType === "system" || selectedNode?.data.entityType === "systemRef"
    ? null
    : selectedNode?.data.raw;
  const selectedBlock = selectedNode?.data.entityType === "block" ? (selectedEntity as Block) : null;
  const selectedGate = selectedNode?.data.entityType === "gate" ? (selectedEntity as Gate) : null;
  const selectedGateInputCount = selectedGate ? gateInputCount(selectedGate.name, nodes, edges) : 0;
  const canvasBlocks = nodes
    .filter((node) => node.data.entityType === "block")
    .map((node) => node.data.raw as Block);

  const loadEditor = useCallback(async () => {
    const generation = ++loadGenerationRef.current;
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      let topologyWarningMessage = "";
      const [blocks, gates, canvas, topology] = await Promise.all([
        listBlocks(system),
        listGates(system),
        getCanvas(system),
        getTopology(system, { expanded: false }).catch((err) => {
          topologyWarningMessage = getErrorMessage(err);
          return null;
        }),
      ]);
      if (generation !== loadGenerationRef.current) return null;
      const isEmptySystem = blocks.length === 0 && gates.length === 0;
      if (isEmptySystem && isMissingRootGateWarning(topologyWarningMessage)) {
        topologyWarningMessage = "";
      }
      const flow = graphToFlow(system, blocks, gates, canvas, topology);
      setLastRamParams(null);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      const savedViewport = canvas.version >= 3 ? readViewport(canvas.viewport) : null;
      if (savedViewport) {
        requestAnimationFrame(() => {
          void reactFlow.setViewport(savedViewport, { duration: 0 });
        });
      } else {
        requestAnimationFrame(() => {
          void reactFlow.fitView({ padding: 0.08, duration: 0 });
        });
      }
      setTopologyWarning(topologyWarningMessage);
      setStatus(isEmptySystem ? "Sistema RBD vazio criado." : "Sistema carregado.");
      return flow;
    } catch (err) {
      if (generation === loadGenerationRef.current) setError(getErrorMessage(err));
      return null;
    } finally {
      if (generation === loadGenerationRef.current) setIsBusy(false);
    }
  }, [reactFlow, setEdges, setNodes, system]);

  const handleAddBlockToGate = useCallback(async (gate: Gate) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const created = await createBlock(system, {
        name: nextEntityName("BLK", nodes),
        model_type: "non_repairable",
        ttf: [1000, 1200],
        suspended: [],
        repairable: false,
        repair_times: [],
        repair_policy: "perfect_repair",
        repair_effectiveness_q: 0,
        feasibility: 0.5,
        r_max: 1,
      });
      await connectBlockToGate(system, created.name, gate.name);
      await loadEditor();
      setStatus(`Bloco ${created.name} incluido em ${gate.name}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [loadEditor, nodes, system]);

  const handleAddGateToSystem = useCallback(async (type: Gate["type"]) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const existingGateCount = countGates(nodes);
      const rootGateName = existingGateCount > 0
        ? (await getTopology(system)).root_gate.name
        : null;
      const created = await createGate(system, {
        name: nextEntityName(gatePrefix(type), nodes),
        type,
        k: type === "koon" ? 2 : 1,
      });
      const createdNode = gateFrameToNode(
        created,
        existingGateCount === 0
          ? firstSystemChildPosition(nodes)
          : nextGatePositionAfter(nodes.find((node) => node.id === `gate:${rootGateName}`), nodes.length),
      );
      placeNodeInSystem(createdNode, nodes.find((node) => node.type === "systemFrame" && node.data.entityType === "system"));
      let nextEdges = edges;
      if (rootGateName) {
        await insertGateAfter(system, rootGateName, created.name);
        nextEdges = addUniqueEdge(nextEdges, `gate:${rootGateName}`, createdNode.id);
      } else {
        await connectGateToSystem(system, created.name);
      }
      const nextNodes = resizeSystemFrameToFit([...nodes, createdNode]);
      setNodes(nextNodes);
      setEdges(nextEdges);
      await saveCanvas(
        system,
        flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport()),
      );
      setStatus(
        rootGateName
          ? `Gate ${created.name} criado e conectado a ${rootGateName}.`
          : `Gate ${created.name} criado como raiz do sistema.`,
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [edges, nodes, reactFlow, setEdges, setNodes, system]);

  const handleAddGateFromGate = useCallback(async (sourceGate: Gate, type: Gate["type"]) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const created = await createGate(system, {
        name: nextEntityName(gatePrefix(type), nodes),
        type,
        k: type === "koon" ? 2 : 1,
      });
      await insertGateAfter(system, sourceGate.name, created.name);
      const sourceNode = nodes.find((node) => node.id === `gate:${sourceGate.name}`);
      const createdNode = gateFrameToNode(
        created,
        nextGatePositionAfter(sourceNode, nodes.length),
      );
      placeNodeInSystem(createdNode, sourceNode?.parentId ? nodes.find((node) => node.id === sourceNode.parentId) : null);
      const nextEdges = addUniqueEdge(edges, `gate:${sourceGate.name}`, createdNode.id);
      const nextNodes = resizeSystemFrameToFit([...nodes, createdNode]);
      setNodes(nextNodes);
      setEdges(nextEdges);
      await saveCanvas(
        system,
        flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport()),
      );
      setStatus(`Gate ${created.name} adicionado à saída de ${sourceGate.name}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [edges, nodes, reactFlow, setEdges, setNodes, system]);

  useEffect(() => {
    analysisGenerationRef.current += 1;
    clearResults();
    setSelectedNode(null);
    setAnalysisTime("");
    setSaveSystemName(system);
    setError("");
    setStatus("");
  }, [clearResults, system]);

  useEffect(() => {
    if (system) void loadEditor();
  }, [loadEditor, system]);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      if ((event.key === "Delete" || event.key === "Backspace") && selectedNode && !isBusy) {
        event.preventDefault();
        void handleDeleteSelected();
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectedNode, isBusy, nodes, edges, system]);

  async function handleSave() {
    setSaveSystemName(system);
    setIsSaveDialogOpen(true);
  }

  async function handleSaveWithName() {
    const nextName = saveSystemName.trim();
    if (!nextName) {
      setError("Informe um nome para o sistema.");
      return;
    }
    if (nextName.includes("/")) {
      setError("Nome do sistema não pode conter '/'.");
      return;
    }

    setError("");
    setIsBusy(true);
    try {
      const savingNodes = nextName === system ? nodes : renameSystemFrameNodes(nodes, system, nextName);
      const viewport = reactFlow.getViewport();
      const payload = flowToCanvas(savingNodes, edges, viewport);
      if (nextName !== system) {
        await updateSystem(system, nextName);
      }
      await saveCanvas(nextName, payload);
      setNodes(savingNodes);
      setIsSaveDialogOpen(false);
      setStatus(nextName === system ? "Layout salvo." : `Sistema salvo como ${nextName}.`);
      if (nextName !== system) {
        navigate(`/systems/${encodeURIComponent(nextName)}`, { replace: true });
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handlePaletteCreate(kind: PaletteItemKind, explicitPosition?: { x: number; y: number }) {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const position = explicitPosition || nextNodePosition(nodes.length);
      let nextNodes = nodes;
      let nextEdges = edges;

      if (kind === "composition") {
        const targetGateName = selectedGate?.name || singleGateName(nodes);
        setSelectedNode(null);
        const availableSystems = (await listSystems()).filter((item) => item.name !== system);
        setSystemOptions(availableSystems);
        setSelectedChildSystem(availableSystems[0]?.name ?? "");
        setSystemInsert({ position, targetGateName });
        setStatus(
          targetGateName
            ? `Escolha um sistema para unir a ${targetGateName}.`
            : "Escolha um sistema e depois conecte o modulo de uniao a um gate.",
        );
        return;
      }

      if (kind === "block") {
        const created = await createBlock(system, {
          name: nextEntityName("BLK", nodes),
          model_type: "non_repairable",
          ttf: [1000, 1200],
          suspended: [],
          repairable: false,
          repair_times: [],
          repair_policy: "perfect_repair",
          repair_effectiveness_q: 0,
          feasibility: 0.5,
          r_max: 1,
        });
        const node = blockToNode(created, position);
        nextNodes = [...nodes, node];

        const targetGateName = selectedGate?.name || singleGateName(nodes);
        if (targetGateName) {
          await connectBlockToGate(system, created.name, targetGateName);
          nextEdges = addUniqueEdge(nextEdges, node.id, `gate:${targetGateName}`);
        }

        setNodes(nextNodes);
        setEdges(nextEdges);
        setSelectedNode(node);
        await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport()));
        setStatus(
          targetGateName
            ? `Bloco ${created.name} criado e conectado a ${targetGateName}.`
            : `Bloco ${created.name} criado. Conecte-o a um gate para calcular.`,
        );
        return;
      }

      const existingGateCount = countGates(nodes);
      const targetGateName = selectedGate?.name;
      const created = await createGate(system, {
        name: nextEntityName(gatePrefix(kind), nodes),
        type: kind,
        k: kind === "koon" ? 2 : 1,
      });
      const node = gateToNode(created, position);
      nextNodes = [...nodes, node];

      if (targetGateName) {
        await connectGateToGate(system, created.name, targetGateName);
        nextEdges = addUniqueEdge(nextEdges, node.id, `gate:${targetGateName}`);
      } else if (existingGateCount === 0) {
        await connectGateToSystem(system, created.name);
      }

      setSelectedNode(node);
      await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport()));
      await loadEditor();
      setStatus(
        existingGateCount === 0
          ? `Gate ${created.name} criado como raiz do sistema.`
          : targetGateName
            ? `Gate ${created.name} criado e conectado a ${targetGateName}.`
            : `Gate ${created.name} criado.`,
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleInsertSystemReference() {
    if (!systemInsert || isBusy) return;
    const childSystem = selectedChildSystem.trim();
    if (!childSystem) {
      setError("Selecione um sistema existente para unir.");
      return;
    }
    if (childSystem === system) {
      setError("Um sistema não pode ser unido a ele mesmo.");
      return;
    }

    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const node = systemRefToNode(childSystem, systemInsert.position);
      let nextNodes = [...nodes, node];
      let nextEdges = edges;
      if (systemInsert.targetGateName) {
        await connectSystemToGate(system, childSystem, systemInsert.targetGateName);
        nextEdges = addUniqueEdge(nextEdges, node.id, `gate:${systemInsert.targetGateName}`);
      }

      setNodes(nextNodes);
      setEdges(nextEdges);
      setSystemInsert(null);
      await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport()));
      if (systemInsert.targetGateName) {
        await loadEditor();
      }
      setStatus(
        systemInsert.targetGateName
          ? `Sistema ${childSystem} unido a ${systemInsert.targetGateName}.`
          : `Modulo de uniao para ${childSystem} inserido. Conecte-o a um gate para calcular.`,
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleConnect(connection: Connection) {
    if (!connection.source || !connection.target || connection.source === connection.target) return;
    const source = parseEntityId(connection.source);
    const target = parseEntityId(connection.target);
    if (!source || !target || target.kind !== "gate") {
      setError("Conecte blocos ou gates de origem a um gate de destino.");
      return;
    }

    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      if (source.kind === "block") {
        await connectBlockToGate(system, source.name, target.name);
      } else if (source.kind === "systemRef") {
        await connectSystemToGate(system, source.name, target.name);
      } else {
        await connectGateToGate(system, source.name, target.name);
      }
      const nextEdges = addUniqueEdge(edges, connection.source, connection.target);
      setEdges(nextEdges);
      await saveCanvas(system, flowToCanvas(nodes, nextEdges, reactFlow.getViewport()));
      await loadEditor();
      setStatus(`${source.name} conectado a ${target.name}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDeleteSelected() {
    if (!selectedNode) return;
    const entity = selectedNode.data.raw;
    if (selectedNode.data.entityType === "block") {
      await handleDeleteBlock(entity as Block);
      return;
    }
    await handleDeleteGate(entity as Gate);
  }

  async function handleDeleteBlock(block: Block) {
    if (!window.confirm(`Excluir o bloco ${block.name}?`)) return;
    await deleteEntity(() => deleteBlock(system, block.name), `Bloco ${block.name} excluido.`);
  }

  async function handleDeleteGate(gate: Gate) {
    if (!window.confirm(`Excluir o gate ${gate.name}? As conexoes desse gate tambem serao removidas.`)) return;
    await deleteEntity(() => deleteGate(system, gate.name), `Gate ${gate.name} e seus componentes excluidos.`);
  }

  async function deleteEntity(action: () => Promise<void>, successMessage: string) {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      await action();
      setSelectedNode(null);
      const refreshed = await loadEditor();
      if (refreshed) {
        await saveCanvas(system, flowToCanvas(refreshed.nodes, refreshed.edges, reactFlow.getViewport()));
      }
      setStatus(successMessage);
    } catch (err) {
      const message = getErrorMessage(err);
      setSelectedNode(null);
      await loadEditor();
      setError(`${message} O canvas foi sincronizado com o servidor.`);
    } finally {
      setIsBusy(false);
    }
  }

  function handlePaletteDrop(event: DragEvent) {
    event.preventDefault();
    const kind = readPaletteKind(event.dataTransfer.getData("application/rbd-palette"));
    if (!kind) return;
    const position = reactFlow.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    void handlePaletteCreate(kind, position);
  }

  function handlePaletteDragOver(event: DragEvent) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  }

  async function handleCalc() {
    const t = getAnalysisTime();
    if (t === null) return;
    await runAnalysis("calc", t, () => runCalc(system, t, 10));
  }

  async function handleSummary() {
    const t = getAnalysisTime();
    if (t === null) return;
    await runAnalysis("summary", t, () => getSummary(system, t));
  }

  async function handleSimulate(params: SimulationParams) {
    setIsRamDialogOpen(false);
    const completed = await runAnalysis("simulate", params.T_missao, () => runSimulation(system, params));
    if (completed) {
      setLastRamParams(params);
      setAnalysisTime(String(params.T_missao));
    }
  }

  async function handleReport() {
    const t = positiveNumber(analysisTime) || lastRamParams?.T_missao || getAnalysisTime();
    if (t === null) return;
    setError("");
    setIsBusy(true);
    try {
      await saveCurrentCanvas();
      const { blob, filename } = await downloadReport(system, t, lastRamParams ?? undefined);
      saveBlob(blob, filename);
      setStatus(
        lastRamParams
          ? `Relatorio PDF com analise RAM gerado para t=${formatHours(t)}.`
          : `Relatorio PDF gerado para t=${formatHours(t)}.`,
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function saveCurrentCanvas() {
    await saveCanvas(system, flowToCanvas(nodes, edges, reactFlow.getViewport()));
  }

  function getAnalysisTime() {
    const normalized = analysisTime.replace(",", ".");
    const value = Number(normalized);
    if (!Number.isFinite(value) || value <= 0) {
      setError("Informe um tempo de análise maior que zero.");
      return null;
    }
    return value;
  }

  async function runAnalysis(type: string, t: number, action: () => Promise<unknown>) {
    const generation = analysisGenerationRef.current;
    setError("");
    setIsBusy(true);
    try {
      await saveCurrentCanvas();
      const result = await action();
      if (generation !== analysisGenerationRef.current) return false;
      setResult(type, system, result);
      setStatus(`${type} executado em t=${formatHours(t)}.`);
      return true;
    } catch (err) {
      if (generation === analysisGenerationRef.current) setError(getErrorMessage(err));
      return false;
    } finally {
      if (generation === analysisGenerationRef.current) setIsBusy(false);
    }
  }

  function handleBlockSaved(updatedBlock: Block) {
    if (selectedBlock && updatedBlock.name !== selectedBlock.name) {
      setSelectedNode(null);
      void loadEditor();
      return;
    }
    setNodes((currentNodes) =>
      currentNodes.map((node) => {
        if (node.id !== `block:${updatedBlock.name}` || node.data.entityType !== "block") return node;
        return {
          ...node,
          data: {
            ...node.data,
            subtitle: updatedBlock.model_type,
            raw: updatedBlock,
          },
        };
      }),
    );
    setSelectedNode((current) => {
      if (!current || current.id !== `block:${updatedBlock.name}`) return current;
      return {
        ...current,
        data: {
          ...current.data,
          subtitle: updatedBlock.model_type,
          raw: updatedBlock,
        },
      };
    });
  }

  function handleGateSaved(updatedGate: Gate) {
    if (selectedGate && updatedGate.name !== selectedGate.name) {
      setSelectedNode(null);
      void loadEditor();
      return;
    }
    setNodes((currentNodes) =>
      currentNodes.map((node) => {
        if (node.id !== `gate:${updatedGate.name}` || node.data.entityType !== "gate") return node;
        return {
          ...node,
          data: {
            ...node.data,
            subtitle: updatedGate.type === "koon" ? `${updatedGate.k}/n` : updatedGate.type,
            raw: updatedGate,
          },
        };
      }),
    );
    setSelectedNode((current) => {
      if (!current || current.id !== `gate:${updatedGate.name}`) return current;
      return {
        ...current,
        data: {
          ...current.data,
          subtitle: updatedGate.type === "koon" ? `${updatedGate.k}/n` : updatedGate.type,
          raw: updatedGate,
        },
      };
    });
  }

  function nextNodePosition(index: number) {
    const rect = flowShellRef.current?.getBoundingClientRect();
    if (rect) {
      return reactFlow.screenToFlowPosition({
        x: rect.left + rect.width / 2 + index * 14,
        y: rect.top + rect.height / 2 + index * 14,
      });
    }
    return { x: 180 + index * 24, y: 140 + index * 24 };
  }

  const defaultViewport = useMemo(() => ({ x: 0, y: 0, zoom: 1 }), []);
  const canvasNodes = useMemo(
    () =>
      nodes.map((node) => {
        if (node.type === "systemFrame" && node.data.entityType === "system") {
          return {
            ...node,
            data: {
              ...node.data,
              addGateDisabled: isBusy,
              onAddGate: handleAddGateToSystem,
            },
          };
        }
        if (node.type !== "gateFrame" || node.data.entityType !== "gate") return node;
        return {
          ...node,
          data: {
            ...node.data,
            addBlockDisabled: isBusy,
            onAddBlock: handleAddBlockToGate,
            addGateDisabled: isBusy,
            onAddGateFromGate: handleAddGateFromGate,
            addGateSide: hasOutputGate(node.id, edges) ? null : "right" as const,
          },
        };
      }),
    [edges, handleAddBlockToGate, handleAddGateFromGate, handleAddGateToSystem, isBusy, nodes],
  );

  return (
    <main className={isPaletteOpen ? "editor-page" : "editor-page palette-collapsed"}>
      {isPaletteOpen ? <Palette onCreate={handlePaletteCreate} disabled={isBusy || !system} /> : null}

      <section className="editor-main">
        <header className="editor-header">
          <div className="editor-title-row">
            <button
              type="button"
              className="icon-action"
              aria-label={isPaletteOpen ? "Ocultar paleta" : "Mostrar paleta"}
              title={isPaletteOpen ? "Ocultar paleta" : "Mostrar paleta"}
              onClick={() => setIsPaletteOpen((current) => !current)}
            >
              =
            </button>
            <Link to="/" className="icon-action" aria-label="Voltar para sistemas" title="Voltar para sistemas">
              H
            </Link>
            <div>
              <Link to="/" className="breadcrumb">Sistemas</Link>
              <h1>{system}</h1>
            </div>
          </div>
          <CanvasToolbar
            onSave={handleSave}
            onCalc={handleCalc}
            onSummary={handleSummary}
            onSimulate={() => setIsRamDialogOpen(true)}
            onReport={handleReport}
            analysisTime={analysisTime}
            onAnalysisTimeChange={setAnalysisTime}
            isBusy={isBusy}
            reportIncludesRam={lastRamParams !== null}
          />
        </header>

        <div className="editor-messages">
          {error && <p className="form-error editor-message">{error}</p>}
          {topologyWarning && !error && <p className="warning-message editor-message">{topologyWarning}</p>}
          {status && !error && <p className="status-message editor-message">{status}</p>}
        </div>

        <div className="flow-shell" ref={flowShellRef}>
          {isBusy && <div className="canvas-state-pill">Carregando canvas...</div>}
          {!isBusy && nodes.length === 0 && (
            <div className="canvas-empty-state">
              <p className="eyebrow">sistema rbd vazio</p>
              <h2>Pronto para montar</h2>
              <p>Use gates e blocos da paleta para construir a topologia.</p>
            </div>
          )}
          <ReactFlow
            nodes={canvasNodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={(connection) => void handleConnect(connection)}
            onNodeClick={(_, node) => {
              if (node.data.entityType === "system" || node.data.entityType === "systemRef") {
                setSelectedNode(null);
                return;
              }
              setSelectedNode(node);
            }}
            onPaneClick={() => setSelectedNode(null)}
            onDrop={handlePaletteDrop}
            onDragOver={handlePaletteDragOver}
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
        {selectedBlock ? (
          <BlockProperties system={system} block={selectedBlock} onSaved={handleBlockSaved} onDelete={handleDeleteBlock} />
        ) : null}
        {selectedGate ? (
          <GateProperties
            system={system}
            gate={selectedGate}
            inputCount={selectedGateInputCount}
            onSaved={handleGateSaved}
            onDelete={handleDeleteGate}
          />
        ) : null}
        {!selectedEntity && systemInsert ? (
          <SystemReferencePanel
            options={systemOptions}
            selectedName={selectedChildSystem}
            targetGateName={systemInsert.targetGateName}
            disabled={isBusy}
            onSelectedNameChange={setSelectedChildSystem}
            onAdd={() => void handleInsertSystemReference()}
            onCancel={() => setSystemInsert(null)}
          />
        ) : null}
        {!selectedEntity && !systemInsert ? <ResultsPanel blocks={canvasBlocks} system={system} /> : null}
      </aside>
      <RamSimulationDialog
        open={isRamDialogOpen}
        defaultMission={positiveNumber(analysisTime) || 8760}
        disabled={isBusy}
        onClose={() => setIsRamDialogOpen(false)}
        onRun={(params) => void handleSimulate(params)}
      />
      <SaveSystemDialog
        open={isSaveDialogOpen}
        value={saveSystemName}
        disabled={isBusy}
        onChange={setSaveSystemName}
        onClose={() => setIsSaveDialogOpen(false)}
        onSave={() => void handleSaveWithName()}
      />
    </main>
  );
}

function SaveSystemDialog({
  open,
  value,
  disabled,
  onChange,
  onClose,
  onSave,
}: {
  open: boolean;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
  onClose: () => void;
  onSave: () => void;
}) {
  if (!open) return null;
  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <form
        className="parameter-dialog save-system-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="save-system-title"
        onSubmit={(event) => {
          event.preventDefault();
          onSave();
        }}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="parameter-dialog-header">
          <div>
            <span className="panel-kicker">salvar sistema</span>
            <h2 id="save-system-title">Nome do sistema</h2>
          </div>
          <button type="button" onClick={onClose} disabled={disabled} aria-label="Fechar">
            x
          </button>
        </div>
        <div className="parameter-grid save-system-grid">
          <label>
            <span>Nome</span>
            <input
              value={value}
              onChange={(event) => onChange(event.target.value)}
              placeholder="Ex.: Compressor_C101"
              disabled={disabled}
              autoFocus
            />
          </label>
        </div>
        <div className="parameter-dialog-actions">
          <button type="button" onClick={onClose} disabled={disabled}>
            Cancelar
          </button>
          <button type="submit" className="primary-action" disabled={disabled || !value.trim()}>
            {disabled ? "Salvando..." : "Salvar"}
          </button>
        </div>
      </form>
    </div>
  );
}

function SystemReferencePanel({
  options,
  selectedName,
  targetGateName,
  disabled,
  onSelectedNameChange,
  onAdd,
  onCancel,
}: {
  options: System[];
  selectedName: string;
  targetGateName: string | null;
  disabled: boolean;
  onSelectedNameChange: (name: string) => void;
  onAdd: () => void;
  onCancel: () => void;
}) {
  return (
    <section className="panel-section system-reference-panel">
      <div className="panel-editor-header">
        <div>
          <p className="panel-kicker">uniao de sistemas</p>
          <h3>Modulo de uniao</h3>
        </div>
        <button type="button" className="secondary-action small-action" onClick={onCancel} disabled={disabled}>
          Cancelar
        </button>
      </div>

      <div className="system-reference-target">
        <span>Destino</span>
        <strong>{targetGateName ?? "Conectar depois"}</strong>
      </div>

      <div className="system-reference-section">
        <label>
          <span>Sistema a unir</span>
          <select
            value={selectedName}
            onChange={(event) => onSelectedNameChange(event.target.value)}
            disabled={disabled || options.length === 0}
          >
            {options.length === 0 ? <option value="">Nenhum sistema disponível</option> : null}
            {options.map((option) => (
              <option value={option.name} key={option.id}>{option.name}</option>
            ))}
          </select>
        </label>
        <button type="button" className="primary-action" onClick={onAdd} disabled={disabled || !selectedName}>
          Unir sistema
        </button>
      </div>
    </section>
  );
}

function blockToNode(block: Block, position: { x: number; y: number }): RbdFlowNode {
  return {
    id: `block:${block.name}`,
    type: "block",
    position,
    data: {
      label: block.name,
      subtitle: block.model_type,
      entityType: "block",
      raw: block,
    },
  };
}

function gateToNode(gate: Gate, position: { x: number; y: number }): RbdFlowNode {
  return {
    id: `gate:${gate.name}`,
    type: "gate",
    position,
    data: {
      label: gate.name,
      subtitle: gate.type === "koon" ? `${gate.k}/n` : gate.type,
      entityType: "gate",
      raw: gate,
    },
  };
}

function gateFrameToNode(gate: Gate, position: { x: number; y: number }): RbdFlowNode {
  return {
    ...gateToNode(gate, position),
    type: "gateFrame",
    style: {
      width: 240,
      height: 126,
    },
  };
}

function systemRefToNode(systemName: string, position: { x: number; y: number }): RbdFlowNode {
  return {
    id: `system-ref:${Date.now()}:${systemName}`,
    type: "systemRef",
    position,
    data: {
      label: systemName,
      subtitle: "UNIAO",
      entityType: "systemRef",
      raw: { name: systemName },
    },
    style: {
      width: Math.max(160, Math.min(260, 40 + systemName.length * 8)),
      height: 84,
    },
  };
}

function firstSystemChildPosition(nodes: RbdFlowNode[]) {
  return nodes.some((node) => node.type === "systemFrame" && node.data.entityType === "system")
    ? { x: 44, y: 72 }
    : { x: 120, y: 90 };
}

function nextGatePositionAfter(sourceNode: RbdFlowNode | undefined, fallbackIndex: number) {
  if (!sourceNode) return { x: 180 + fallbackIndex * 24, y: 140 + fallbackIndex * 24 };
  const width = numericStyleValue(sourceNode.style?.width, 240);
  return {
    x: sourceNode.position.x + width + 96,
    y: sourceNode.position.y,
  };
}

function placeNodeInSystem(node: RbdFlowNode, systemFrame: RbdFlowNode | null | undefined) {
  if (!systemFrame) return;
  node.parentId = systemFrame.id;
  node.extent = "parent";
}

function resizeSystemFrameToFit(nodes: RbdFlowNode[]) {
  const systemFrame = nodes.find((node) => node.type === "systemFrame" && node.data.entityType === "system");
  if (!systemFrame) return nodes;

  const systemWidth = numericStyleValue(systemFrame.style?.width, 320);
  const systemHeight = numericStyleValue(systemFrame.style?.height, 180);
  const childBounds = nodes
    .filter((node) => node.parentId === systemFrame.id)
    .reduce(
      (bounds, node) => {
        const width = numericStyleValue(node.style?.width, 180);
        const height = numericStyleValue(node.style?.height, 100);
        return {
          maxX: Math.max(bounds.maxX, node.position.x + width),
          maxY: Math.max(bounds.maxY, node.position.y + height),
        };
      },
      { maxX: 0, maxY: 0 },
    );

  const nextWidth = Math.max(systemWidth, childBounds.maxX + 52);
  const nextHeight = Math.max(systemHeight, childBounds.maxY + 40);
  if (nextWidth === systemWidth && nextHeight === systemHeight) return nodes;

  return nodes.map((node) => {
    if (node.id !== systemFrame.id) return node;
    return {
      ...node,
      style: {
        ...node.style,
        width: nextWidth,
        height: nextHeight,
      },
    };
  });
}

function renameSystemFrameNodes(nodes: RbdFlowNode[], currentName: string, nextName: string) {
  const currentId = `system:${currentName}`;
  const nextId = `system:${nextName}`;
  return nodes.map((node) => {
    const renamedParentId = node.parentId === currentId ? nextId : node.parentId;
    if (node.id !== currentId) {
      return renamedParentId === node.parentId ? node : { ...node, parentId: renamedParentId };
    }
    return {
      ...node,
      id: nextId,
      parentId: renamedParentId,
      data: {
        ...node.data,
        label: nextName,
        raw: { name: nextName },
      },
    };
  });
}

function readViewport(raw: Record<string, unknown> | null) {
  if (!raw) return null;
  const { x, y, zoom } = raw;
  if (
    typeof x !== "number" || !Number.isFinite(x) ||
    typeof y !== "number" || !Number.isFinite(y) ||
    typeof zoom !== "number" || !Number.isFinite(zoom) || zoom <= 0
  ) return null;
  return { x, y, zoom };
}

function addUniqueEdge(currentEdges: Edge[], source: string, target: string) {
  if (currentEdges.some((edge) => edge.source === source && edge.target === target)) return currentEdges;
  return addEdge(
    {
      id: `${source}->${target}`,
      source,
      target,
      type: "smoothstep",
    },
    currentEdges,
  );
}

function parseEntityId(id: string) {
  const [kind, ...nameParts] = id.split(":");
  if ((kind !== "block" && kind !== "gate" && kind !== "system-ref") || nameParts.length === 0) return null;
  const name = kind === "system-ref" ? nameParts.slice(1).join(":") : nameParts.join(":");
  if (!name) return null;
  return { kind: kind === "system-ref" ? "systemRef" : kind, name } as {
    kind: "block" | "gate" | "systemRef";
    name: string;
  };
}

function nextEntityName(prefix: string, nodes: RbdFlowNode[]) {
  const names = new Set(nodes.map((node) => node.data.raw.name));
  for (let index = 1; index < 1000; index += 1) {
    const candidate = `${prefix}_${String(index).padStart(2, "0")}`;
    if (!names.has(candidate)) return candidate;
  }
  return `${prefix}_${Date.now()}`;
}

function gatePrefix(type: Gate["type"]) {
  if (type === "series") return "SERIE";
  if (type === "parallel") return "PAR";
  return "KOON";
}

function readPaletteKind(value: string): PaletteItemKind | null {
  return value === "composition" || value === "block" || value === "series" || value === "parallel" || value === "koon"
    ? value
    : null;
}

function countGates(nodes: RbdFlowNode[]) {
  return nodes.filter((node) => node.data.entityType === "gate").length;
}

function singleGateName(nodes: RbdFlowNode[]) {
  const gates = nodes.filter((node) => node.data.entityType === "gate");
  return gates.length === 1 ? gates[0].data.raw.name : null;
}

function gateInputCount(gateName: string, nodes: RbdFlowNode[], edges: Edge[]) {
  const gateId = `gate:${gateName}`;
  const countableNestedIds = new Set(
    nodes
      .filter((node) => node.parentId === gateId && isCountableGateInput(node))
      .map((node) => node.id),
  );
  const connectedSources = new Set(
    edges
      .filter((edge) => edge.target === gateId && !edge.id.startsWith("internal:"))
      .map((edge) => edge.source)
      .filter((source) => {
        if (countableNestedIds.has(source)) return false;
        const sourceNode = nodes.find((node) => node.id === source);
        return sourceNode ? isCountableGateInput(sourceNode) : false;
      }),
  );
  return countableNestedIds.size + connectedSources.size;
}

function isCountableGateInput(node: RbdFlowNode) {
  return node.data.entityType === "block" || node.data.entityType === "systemRef";
}

function hasOutputGate(gateId: string, edges: Edge[]) {
  return edges.some((edge) => edge.source === gateId && edge.target.startsWith("gate:"));
}

function numericStyleValue(value: unknown, fallback: number) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function formatHours(value: number) {
  return `${value.toLocaleString("pt-BR", { maximumFractionDigits: 3 })} h`;
}

function positiveNumber(value: string) {
  const parsed = Number(value.replace(",", "."));
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function isMissingRootGateWarning(message: string) {
  return message.startsWith("Nenhum gate conectado ao sistema");
}
