import {ScenarioContext,ScenarioPanel,type Binding,type ConditionalResult} from "../components/panels/OperatingScenario";
import { RgaDialog } from "../components/panels/RgaDialog";
import { BcoDialog } from "../components/panels/BcoDialog";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Activity, CheckCircle2, ChevronRight, GitMerge, Home, PanelBottom, PanelLeft, PanelRight, Plus, Save, Settings2, Workflow, X } from "lucide-react";
import {
  Background,
  Controls,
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
import { appendBlockSuspended, appendBlockTTF, connectBlockToGate, createBlock, deleteBlock, listBlocks, updateBlock } from "../api/blocks";
import { getCanvas, saveCanvas } from "../api/canvas";
import { api, getErrorMessage } from "../api/client";
import { connectGateToGate, connectGateToSystem, createGate, createParallelBranch, deleteGate, insertGateAfter, listGates, parallelWithExistingGate } from "../api/gates";
import { appendFailureModeTTF, createFailureMode, listFailureModes } from "../api/failureModes";
import { downloadReport, getSummary, runArincIC, runCalc, runSimulation, runMaintenanceCost, type ArincICParams, type SimulationParams, type MaintenanceCostParams } from "../api/analysis";
import { getTopology } from "../api/topology";
import { connectSystemToGate } from "../api/system-composition";
import { createSystem, listSystems, updateSystem } from "../api/systems";
import { BlockNode } from "../components/canvas/BlockNode";
import { CanvasToolbar } from "../components/canvas/CanvasToolbar";
import { CommandConsole } from "../components/canvas/CommandConsole";
import { PaneResizeHandle } from "../components/layout/PaneResizeHandle";
import { GateNode } from "../components/canvas/GateNode";
import { GateFrameNode } from "../components/canvas/GateFrameNode";
import { SystemFrameNode } from "../components/canvas/SystemFrameNode";
import { Palette, type PaletteItemKind } from "../components/canvas/Palette";
import { SystemRefNode } from "../components/canvas/SystemRefNode";
import { ArincICDialog } from "../components/panels/ArincICDialog";
import { BlockProperties } from "../components/panels/BlockProperties";
import { GateProperties } from "../components/panels/GateProperties";
import { ResultsPanel } from "../components/panels/ResultsPanel";
import { RamSimulationDialog } from "../components/panels/RamSimulationDialog";
import { MaintenanceCostDialog, supportsMaintenanceCost } from "../components/panels/MaintenanceCostDialog";
import { useResultsStore } from "../store/results";
import { Terminal, Join, Junction } from "../components/canvas/DirectNodes";
import { directNode, junctionNode, restoreDirect, start, end, terminal, wire, canWire, freeSlot, organize, simplifyParallelLayer } from "../utils/direct-flow";
import { graphToFlow } from "../utils/graph-to-flow";
import type { Block, Gate, System, SystemTopology } from "../types/api";
import { flowToCanvas } from "../utils/flow-to-canvas";
import { nextSeriesInsertionSource, type RbdFlowNode, type RbdNodeData } from "../utils/graph-to-flow";
import { graphToGroupedFlow } from "../utils/graph-to-grouped-flow";
import type { RbdCommand } from "../utils/rbd-command";

const DEFAULT_PROPERTIES_WIDTH = 280;
const DEFAULT_CONSOLE_HEIGHT = 300;
const MIN_PROPERTIES_WIDTH = 220;
const MIN_CONSOLE_HEIGHT = 170;

function readPaneSize(key: string, fallback: number, min: number, max: number) {
  try {
    const saved = Number(window.localStorage.getItem(key));
    return Number.isFinite(saved) && saved >= min && saved <= max ? saved : fallback;
  } catch {
    return fallback;
  }
}

const nodeTypes: NodeTypes = {
  terminal: Terminal, join: Join, junction: Junction,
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
  const { setResult, clear: clearResults, lastResult, lastSystem, lastType } = useResultsStore();
  const analysisGenerationRef = useRef(0);
  const loadGenerationRef = useRef(0);
  const [nodes, setNodes, onNodesChange] = useNodesState<RbdFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node<RbdNodeData> | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [topologyWarning, setTopologyWarning] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [bcoHours,setBcoHours] = useState<number | null>(null);
  const [profiles,setProfiles]=useState<Binding[]>([]);
  const [analysisTime, setAnalysisTime] = useState("8760");
  const [canvasInterpretation, setCanvasInterpretation] = useState<"canvas" | "graph">("canvas");
  const [isPaletteOpen, setIsPaletteOpen] = useState(true);
  const [isPaletteVisible, setIsPaletteVisible] = useState(false);
  const [isRightPanelVisible, setIsRightPanelVisible] = useState(true);
  const [rgaOpen, setRgaOpen] = useState(false);
  const [isRamDialogOpen, setIsRamDialogOpen] = useState(false);
  const [isArincDialogOpen, setIsArincDialogOpen] = useState(false);
  const [isMaintenanceDialogOpen, setIsMaintenanceDialogOpen] = useState(false);
  const [isSaveDialogOpen, setIsSaveDialogOpen] = useState(false);
  const [isConsoleOpen, setIsConsoleOpen] = useState(false);
  const [propertiesWidth, setPropertiesWidth] = useState(() => readPaneSize("rbd-studio-properties-width", DEFAULT_PROPERTIES_WIDTH, MIN_PROPERTIES_WIDTH, 560));
  const [consoleHeight, setConsoleHeight] = useState(() => readPaneSize("rbd-studio-console-height", DEFAULT_CONSOLE_HEIGHT, MIN_CONSOLE_HEIGHT, 600));
  const [viewportSize, setViewportSize] = useState(() => ({ width: window.innerWidth, height: window.innerHeight }));
  const maxPropertiesWidth = viewportSize.width <= 760 ? 560 : Math.max(MIN_PROPERTIES_WIDTH, Math.min(560, viewportSize.width - 400));
  const maxConsoleHeight = viewportSize.width <= 760 ? 600 : Math.max(MIN_CONSOLE_HEIGHT, Math.min(600, viewportSize.height - 64 - 240));
  const [saveSystemName, setSaveSystemName] = useState(system);
  const [lastRamParams, setLastRamParams] = useState<SimulationParams | null>(null);
  const [lastArincParams, setLastArincParams] = useState<ArincICParams | null>(null);
  const [lastMaintenanceParams, setLastMaintenanceParams] = useState<MaintenanceCostParams | null>(null);
  const [systemInsert, setSystemInsert] = useState<{
    position: { x: number; y: number };
    targetGateName: string | null;
  } | null>(null);
  const [systemOptions, setSystemOptions] = useState<System[]>([]);
  const [selectedChildSystem, setSelectedChildSystem] = useState("");

  const selectedEntity = selectedNode?.data.entityType === "system" || selectedNode?.data.entityType === "systemRef" || selectedNode?.data.entityType === "junction"
    ? null
    : selectedNode?.data.raw;
  const selectedJunction = selectedNode?.data.entityType === "junction";
  const selectedBlock = selectedNode?.data.entityType === "block" ? (selectedEntity as Block) : null;
  const selectedGate = selectedNode?.data.entityType === "gate" ? (selectedEntity as Gate) : null;
  const selectedGateInputCount = selectedGate ? (nodes.some((node) => node.type === "terminal")
    ? directGateInputCount(`gate:${selectedGate.name}`, edges)
    : gateInputCount(selectedGate.name, nodes, edges)) : 0;
  const selectedBlockNode = selectedBlock ? nodes.find((node) => node.id === `block:${selectedBlock.name}`) : null;
  const selectedBlockGateName = selectedBlockNode?.data.parentGate ??
    edges.find((edge) => edge.source === selectedBlockNode?.id && edge.target.startsWith("gate:"))?.target.slice(5) ?? null;
  const availableGateNames = nodes
    .filter((node) => node.data.entityType === "gate")
    .map((node) => (node.data.raw as Gate).name)
    .sort((a, b) => a.localeCompare(b));
  const canvasBlocks = nodes
    .filter((node) => node.data.entityType === "block")
    .map((node) => node.data.raw as Block);
  const report = lastSystem === system && lastResult && typeof lastResult === "object"
    ? lastResult as Record<string, unknown> : null;
  const scenarioResult=lastType==="conditional"&&report?report as unknown as ConditionalResult:null;
  const missionMetric = readMissionMetric(report);
  const availability = typeof report?.availability === "number" ? report.availability : null;
  const ramFinal = typeof report?.availability_final === "number" ? report.availability_final : null;
  const success = typeof report?.mission_success === "number" ? report.mission_success : null;
  const meanAvailability = typeof report?.A_mean === "number";

  const direct = nodes.some(n => n.type === "terminal");
  const [diagramTopology, setDiagramTopology] = useState<SystemTopology | null>(null);
  const loadEditor = useCallback(async () => {
    const generation = ++loadGenerationRef.current;
    setError("");
    setTopologyWarning("");
    setStatus("");
    setIsBusy(true);
    try {
      let topologyWarningMessage = "";
      const [blocks, gates, canvas] = await Promise.all([
        listBlocks(system), listGates(system), getCanvas(system),
      ]);
      const useDirect = canvas.version === 4 || gates.length === 0;
      const topology = useDirect ? null : await getTopology(system, { expanded: false }).catch((err) => {
        topologyWarningMessage = getErrorMessage(err);
        return null;
      });
      if (generation !== loadGenerationRef.current) return null;
      const flow = useDirect ? restoreDirect(blocks, gates, canvas)
        : graphToGroupedFlow(system, blocks, gates, canvas, topology);
      setCanvasInterpretation(canvas.interpretation ?? "canvas");
      setLastRamParams(null);
      setLastArincParams(null);
      setLastMaintenanceParams(null);
      setDiagramTopology(topology);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      const savedViewport = canvas.version === 4 || (canvas.version >= 3 && canvas.nodes.some((node) => node.type === "systemFrame"))
        ? readViewport(canvas.viewport) : null;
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
        ttf: [],
        suspended: [],
        repairable: false,
        repair_times: [],
        repair_policy: "perfect_repair",
        repair_effectiveness_q: 0,
        feasibility: 0.5,
        r_max: 1,
      });
      await connectBlockToGate(system, created.name, gate.name);
      const flow = await loadEditor();
      if (!flow) throw new Error("Bloco criado, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setSelectedNode(flow.nodes.find((node) => node.id === `block:${created.name}`) ?? null);
      setIsRightPanelVisible(true);
      setStatus(`Bloco ${created.name} incluído em ${gate.name}. Informe os TTFs no painel lateral.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [canvasInterpretation, loadEditor, nodes, reactFlow, system]);

  const handleAddGateToSystem = useCallback(async (type: Gate["type"]) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const existingGateCount = countGates(nodes);
      const insertionSource = existingGateCount > 0
        ? await getTopology(system, { expanded: false }).then(nextSeriesInsertionSource).catch((err) => {
            if (isMissingRootGateWarning(getErrorMessage(err))) return null;
            throw err;
          })
        : null;
      const created = await createGate(system, {
        name: nextEntityName(gatePrefix(type), nodes),
        type,
        k: type === "koon" ? 2 : 1,
      });
      if (insertionSource) {
        await insertGateAfter(system, insertionSource, created.name);
      } else {
        await connectGateToSystem(system, created.name);
      }
      const flow = await loadEditor();
      if (!flow) throw new Error("Gate criado, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setStatus(
        insertionSource
          ? `Gate ${created.name} adicionado como próxima etapa em série após ${insertionSource}.`
          : `Gate ${created.name} criado como raiz do sistema.`,
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [canvasInterpretation, edges, loadEditor, nodes, reactFlow, setEdges, setNodes, system]);

  const handleWrapGateInParallel = useCallback(async (sourceGate: Gate, otherGateName: string | null) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      const parallelName = nextEntityName("PAR", nodes);
      const seriesName = otherGateName ?? nextEntityName("SERIE", nodes);
      if (otherGateName) {
        await parallelWithExistingGate(system, sourceGate.name, parallelName, otherGateName);
      } else {
        await createParallelBranch(system, sourceGate.name, parallelName, seriesName);
      }
      setSelectedNode(null);
      const flow = await loadEditor();
      if (!flow) throw new Error("Ramos criados, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setStatus(otherGateName
        ? `${sourceGate.name} e ${seriesName} agora são ramos de ${parallelName}.`
        : `${sourceGate.name} permanece com seus componentes em ${parallelName}. Adicione blocos ao novo ramo ${seriesName}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [canvasInterpretation, loadEditor, nodes, reactFlow, system]);

  const handleAddGateToGate = useCallback(async (parentGate: Gate, type: Gate["type"]) => {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      if (parentGate.type !== "parallel" && parentGate.type !== "koon") {
        throw new Error("Adicione ramos apenas dentro de gates paralelos ou k/n.");
      }
      const created = await createGate(system, {
        name: nextEntityName(gatePrefix(type), nodes),
        type,
        k: type === "koon" ? 2 : 1,
      });
      await connectGateToGate(system, created.name, parentGate.name);
      setSelectedNode(null);
      const flow = await loadEditor();
      if (!flow) throw new Error("Gate criado, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setStatus(`Ramo ${created.name} adicionado a ${parentGate.name}. Adicione blocos dentro dele.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [canvasInterpretation, loadEditor, nodes, reactFlow, system]);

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
      const flow = await loadEditor();
      if (!flow) throw new Error("Gate criado, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setStatus(`Gate ${created.name} adicionado como próxima etapa em série após ${sourceGate.name}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }, [canvasInterpretation, edges, loadEditor, nodes, reactFlow, setEdges, setNodes, system]);

  useEffect(() => {
    if (!status) return;
    const timeout = window.setTimeout(() => setStatus(""), 4500);
    return () => window.clearTimeout(timeout);
  }, [status]);

  useEffect(() => {
    analysisGenerationRef.current += 1;
    setProfiles([]);
    clearResults();
    setSelectedNode(null);
    setAnalysisTime("8760");
    setLastArincParams(null);
    setLastMaintenanceParams(null);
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
      if (target?.closest("dialog, input, textarea, select, [contenteditable='true']")) return;
      if (direct && !isBusy && ["Delete","Backspace"].includes(event.key) && edges.some(e=>e.selected)) {
        event.preventDefault();
        const remaining = edges.filter((edge) => !edge.selected);
        setIsBusy(true);
        void saveCanvas(system, flowToCanvas(nodes, remaining, reactFlow.getViewport(), canvasInterpretation))
          .then(() => { setEdges(remaining); clearResults(); })
          .catch((err) => setError(getErrorMessage(err)))
          .finally(() => setIsBusy(false));
        return;
      }
      if ((event.key === "Delete" || event.key === "Backspace") && selectedNode && !isBusy) {
        event.preventDefault();
        void handleDeleteSelected();
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectedNode, isBusy, nodes, edges, system, direct, canvasInterpretation, reactFlow, clearResults]);

  async function editDirectly() {
    if (!diagramTopology || nodes.some(n => n.data.entityType === "systemRef")) {
      setError("A edição livre exige uma topologia sem referências externas.");
      return;
    }
    if (!window.confirm("Converter para edição direta? As ligações desenhadas passarão a definir o cálculo e as posições serão reorganizadas.")) return;
    const gates = nodes.filter(n=>n.data.entityType==="gate").map(n=>n.data.raw as Gate);
    const flow = graphToFlow(system, canvasBlocks, gates, undefined, diagramTopology, "compact");
    if (flow.nodes.some(n=>n.type==="systemRef") || new Set(flow.nodes.map(n=>n.id)).size!==flow.nodes.length) {
      setError("Mantenha o editor hierárquico para referências ou componentes repetidos.");
      return;
    }
    const items = flow.nodes.map(n=>directNode(n.data.raw as Gate | Block, n.position));
    const links = flow.edges.map(e=>wire(e.source,e.target));
    const left = terminal(start,0,110);
    const right = terminal(end,Math.max(...items.map(n=>n.position.x),120)+240,110);
    for (const n of items) {
      if (!flow.edges.some(e=>e.target===n.id) && flow.edges.some(e=>e.source===n.id)) links.push(wire(start,n.id));
      if (!flow.edges.some(e=>e.source===n.id) && flow.edges.some(e=>e.target===n.id)) links.push(wire(n.id,end));
    }
    if (items.length===1) links.push(wire(start,items[0].id),wire(items[0].id,end));
    const arranged = organize([left, ...items, right], links);
    setIsBusy(true);
    try {
      await saveCanvas(system, { ...flowToCanvas(arranged, links, reactFlow.getViewport(), canvasInterpretation), viewport: null });
      setNodes(arranged);
      setEdges(links);
      setSelectedNode(null);
      clearResults();
      setStatus("Editor direto ativado. As ligações são salvas automaticamente.");
      requestAnimationFrame(() => void reactFlow.fitView({ padding: 0.12 }));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleSave() {
    if (direct) {
      setIsBusy(true);
      setError("");
      try { await saveCurrentCanvas(); setStatus("Diagrama salvo."); }
      catch(err) { setError(getErrorMessage(err)); }
      finally { setIsBusy(false); }
      return;
    }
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
      const payload = flowToCanvas(savingNodes, edges, viewport, canvasInterpretation);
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
      const position = explicitPosition || (direct ? freeSlot(nodes) : nextNodePosition(nodes.length));
      if (direct && kind === "composition") throw new Error("União de sistemas disponível no editor hierárquico.");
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
          ttf: [],
          suspended: [],
          repairable: false,
          repair_times: [],
          repair_policy: "perfect_repair",
          repair_effectiveness_q: 0,
          feasibility: 0.5,
          r_max: 1,
        });
        const node = direct ? directNode(created, position) : blockToNode(created, position);
        nextNodes = [...nodes, node];
        if (direct) {
          await addDirectNode(node);
          return;
        }

        const targetGateName = selectedGate?.name || singleGateName(nodes);
        if (targetGateName) {
          await connectBlockToGate(system, created.name, targetGateName);
          nextEdges = addUniqueEdge(nextEdges, node.id, `gate:${targetGateName}`);
        }

        setNodes(nextNodes);
        setEdges(nextEdges);
        setSelectedNode(node);
        setIsRightPanelVisible(true);
        await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport(), canvasInterpretation));
        if (targetGateName) {
          const flow = await loadEditor();
          if (!flow) throw new Error("Bloco criado, mas não foi possível atualizar o canvas.");
          await saveRebuiltCanvas(flow);
          setSelectedNode(flow.nodes.find((item) => item.id === node.id) ?? node);
        }
        setStatus(
          targetGateName
            ? `Bloco ${created.name} conectado a ${targetGateName}. Informe os TTFs no painel lateral.`
            : `Bloco ${created.name} criado. Informe os TTFs no painel lateral e conecte-o a um gate.`,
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
      if (direct) {
        await addDirectNode(directNode(created, position));
        if (kind === "koon") setStatus("Votação criada com k = 2. Ligue os ramos à esquerda, conecte a saída à direita e ajuste k no painel Propriedades.");
        return;
      }
      const node = gateToNode(created, position);
      nextNodes = [...nodes, node];

      if (targetGateName) {
        await connectGateToGate(system, created.name, targetGateName);
        nextEdges = addUniqueEdge(nextEdges, node.id, `gate:${targetGateName}`);
      } else if (existingGateCount === 0) {
        await connectGateToSystem(system, created.name);
      }

      setSelectedNode(node);
      const flow = await loadEditor();
      if (!flow) throw new Error("Gate criado, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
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
      await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport(), canvasInterpretation));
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

  async function addDirectNode(node: RbdFlowNode) {
    const next = [...nodes,node];
    setNodes(next);
    setSelectedNode(node);
    setIsRightPanelVisible(true);
    clearResults();
    requestAnimationFrame(()=>void reactFlow.fitView({padding:0.12,maxZoom:1.3}));
    await saveCanvas(system, flowToCanvas(next, edges, reactFlow.getViewport(), canvasInterpretation));
  }

  async function handleSimplifyParallel() {
    const simplified = simplifyParallelLayer(nodes, edges);
    if (!simplified) return;
    setError("");
    setIsBusy(true);
    try {
      await saveCanvas(system, flowToCanvas(simplified.nodes, simplified.edges, reactFlow.getViewport(), canvasInterpretation));
      setNodes(simplified.nodes);
      setEdges(simplified.edges);
      setSelectedNode(null);
      clearResults();
      setStatus("Ligações paralelas reunidas em uma junção. O cálculo permanece equivalente.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleAddJunction() {
    const center = nextNodePosition(0);
    const node = junctionNode({ x: center.x - 6, y: center.y - 6 });
    setError("");
    setIsBusy(true);
    try {
      const nextNodes = [...nodes, node];
      await saveCanvas(system, flowToCanvas(nextNodes, edges, reactFlow.getViewport(), canvasInterpretation));
      setNodes(nextNodes);
      setSelectedNode(node);
      setIsRightPanelVisible(true);
      clearResults();
      setStatus("Junção criada. Conecte a e f à esquerda; ligue b, c e d à direita.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleConnect(connection: Connection) {
    if (direct) {
      const {source,target} = connection;
      if (!source || !target || !canWire(edges,source,target)) {
        setError("Ligação inválida, duplicada ou cíclica.");
        return;
      }
      const targetGate = nodes.find((node) => node.id === target)?.data.raw as Gate | undefined;
      if (source === "terminal:start" && targetGate?.type === "koon") {
        setError("Ligue Início aos ativos dos ramos; conecte as saídas deles à votação.");
        return;
      }
      setError("");
      setIsBusy(true);
      try {
        const nextEdges = [...edges, wire(source, target)];
        await saveCanvas(system, flowToCanvas(nodes, nextEdges, reactFlow.getViewport(), canvasInterpretation));
        setEdges(nextEdges);
        setSelectedNode(null);
        clearResults();
      } catch (err) {
        setError(getErrorMessage(err));
      } finally {
        setIsBusy(false);
      }
      return;
    }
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
      await saveCanvas(system, flowToCanvas(nodes, nextEdges, reactFlow.getViewport(), canvasInterpretation));
      const flow = await loadEditor();
      if (!flow) throw new Error("Conexão salva, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setStatus(`${source.name} conectado a ${target.name}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleConnectBlockToGate(gateName: string) {
    if (!selectedBlock || !gateName || gateName === selectedBlockGateName) return;
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      await saveCurrentCanvas();
      await connectBlockToGate(system, selectedBlock.name, gateName);
      const flow = await loadEditor();
      if (!flow) throw new Error("Conexão salva, mas não foi possível atualizar o canvas.");
      await saveRebuiltCanvas(flow);
      setSelectedNode(flow.nodes.find((node) => node.id === `block:${selectedBlock.name}`) ?? null);
      clearResults();
      setStatus(`${selectedBlock.name} conectado a ${gateName}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDeleteSelected() {
    if (!selectedNode) return;
    const entity = selectedNode.data.raw;
    if (selectedNode.data.entityType === "junction") {
      if (!window.confirm("Excluir esta junção e suas ligações?")) return;
      const remaining = nodes.filter(n => n.id !== selectedNode.id);
      const kept = edges.filter(e => e.source !== selectedNode.id && e.target !== selectedNode.id);
      setIsBusy(true);
      try {
        await saveCanvas(system, flowToCanvas(remaining, kept, reactFlow.getViewport(), canvasInterpretation));
        setNodes(remaining);
        setEdges(kept);
        setSelectedNode(null);
        clearResults();
        setStatus("Junção excluída.");
      } catch (err) {
        setError(getErrorMessage(err));
      } finally {
        setIsBusy(false);
      }
      return;
    }
    if (selectedNode.data.entityType === "block") {
      await handleDeleteBlock(entity as Block);
      return;
    }
    await handleDeleteGate(entity as Gate);
  }

  async function handleDeleteBlock(block: Block) {
    if (!window.confirm(`Excluir o bloco ${block.name}?`)) return;
    setProfiles(prev=>prev.filter(b=>b.block!==block.name));
    await deleteEntity(() => deleteBlock(system, block.name), `Bloco ${block.name} excluido.`);
  }

  async function handleDeleteGate(gate: Gate) {
    if (!window.confirm(`Excluir o gate ${gate.name}? Seus componentes serão mantidos no sistema, mas ficarão desconectados.`)) return;
    await deleteEntity(() => deleteGate(system, gate.name), `Gate ${gate.name} excluído. Reconecte os componentes que ficaram soltos.`);
  }

  async function deleteEntity(action: () => Promise<void>, successMessage: string) {
    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    try {
      await action();
      if (direct && selectedNode) {
        const remaining = nodes.filter(n=>n.id!==selectedNode.id);
        const kept = edges.filter(e=>e.source!==selectedNode.id && e.target!==selectedNode.id);
        setNodes(remaining);
        setEdges(kept);
        setSelectedNode(null);
        clearResults();
        await saveCanvas(system, flowToCanvas(remaining,kept,reactFlow.getViewport(),canvasInterpretation));
        setStatus(successMessage);
        return;
      }
      setSelectedNode(null);
      const refreshed = await loadEditor();
      if (refreshed) {
        await saveRebuiltCanvas(refreshed);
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

  async function runScenario(next:Binding[],t:number){
    const generation=analysisGenerationRef.current;
    setError("");setIsBusy(true);
    try{
      await saveCurrentCanvas();
      const {data}=await api.post<ConditionalResult>("/systems/"+encodeURIComponent(system)+"/conditional-rbd",{mission:t,profiles:next});
      if(generation!==analysisGenerationRef.current)return;
      setProfiles(next);setAnalysisTime(String(t));setResult("conditional",system,data);
      useResultsStore.getState().setBasis("reliability");
      setSelectedNode(null);setStatus("Cenário operacional calculado.");
    }finally{if(generation===analysisGenerationRef.current)setIsBusy(false)}
  }

  function applyProfile(b:Binding,t:number){
    return runScenario([...profiles.filter(x=>x.block!==b.block),b],t);
  }

  async function removeProfile(name?:string){
    const next=profiles.filter(b=>name&&b.block!==name);
    setProfiles(next);clearResults();
    const t=getAnalysisTime();
    if(t===null)return;
    if(!next.length){await runAnalysis("calc",t,()=>runCalc(system,t,10));return}
    try{await runScenario(next,t)}catch(e){setError(getErrorMessage(e))}
  }

  async function handleCalc() {
    const t = getAnalysisTime();
    if (t === null) return;
    if(profiles.length){
      try{await runScenario(profiles,t)}catch(e){setError(getErrorMessage(e))}
      return;
    }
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

  async function handleArincIC(params: ArincICParams) {
    setIsArincDialogOpen(false);
    const completed = await runAnalysis("arinc-ic", params.t, () => runArincIC(system, params));
    if (completed) {
      setLastArincParams(params);
      setAnalysisTime(String(params.t));
      setSelectedNode(null);
      setSystemInsert(null);
    }
  }

  async function handleMaintenanceCost(params: MaintenanceCostParams) {
    setIsMaintenanceDialogOpen(false);
    const completed = await runAnalysis("maintenance-cost", null, () => runMaintenanceCost(system, params));
    if (completed) {
      setLastMaintenanceParams(params);
      setSelectedNode(null);
      setSystemInsert(null);
      setIsRightPanelVisible(true);
    }
  }

  async function handleReport() {
    const t = positiveNumber(analysisTime) || lastRamParams?.T_missao || getAnalysisTime();
    if (t === null) return;
    setError("");
    setIsBusy(true);
    try {
      await saveCurrentCanvas();
      const { blob, filename } = await downloadReport(system, t, lastRamParams ?? undefined, lastArincParams ?? undefined, lastMaintenanceParams ?? undefined);
      saveBlob(blob, filename);
      const analyses = [lastRamParams ? "RAM" : null, lastArincParams ? "ARINC-IC" : null, lastMaintenanceParams ? "custo de manutenção" : null].filter(Boolean).join(" + ");
      setStatus(`Relatório PDF${analyses ? ` com ${analyses}` : ""} gerado para t=${formatHours(t)}.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  async function saveCurrentCanvas() {
    await saveCanvas(system, flowToCanvas(nodes, edges, reactFlow.getViewport(), canvasInterpretation));
  }

  // Structural edits change the drawing bounds. The next load should fit the rebuilt
  // diagram to the current pane instead of restoring a viewport captured before fitView.
  async function saveRebuiltCanvas(flow: { nodes: RbdFlowNode[]; edges: Edge[] }, interpretation = canvasInterpretation) {
    await saveCanvas(system, { ...flowToCanvas(flow.nodes, flow.edges, reactFlow.getViewport(), interpretation), viewport: null });
  }

  async function executeCommand(command: RbdCommand): Promise<string> {
    if (command.kind === "help" || command.kind === "clear") return "";
    if (command.kind === "system-create") {
      const created = await createSystem(command.name);
      clearResults();
      navigate("/systems/" + encodeURIComponent(created.name));
      return "Sistema " + created.name + " criado e aberto.";
    }
    if (command.kind === "system-list") {
      const systems = await listSystems();
      return systems.length ? systems.map((item) => item.name).join("\n") : "Nenhum sistema cadastrado.";
    }
    if (command.kind === "system-topology") {
      const topology = await getTopology(command.system, { expanded: false });
      if (command.raw) return JSON.stringify(topology, null, 2);
      const lines = ["Raiz: " + topology.root_gate.name];
      const visited = new Set<string>();
      function renderGate(name: string, depth: number) {
        const gate = topology.gates[name];
        if (!gate) return;
        lines.push("  ".repeat(depth) + name + " [" + gate.type + (gate.type === "koon" ? " k=" + gate.k : "") + "]");
        if (visited.has(name)) return;
        visited.add(name);
        for (const child of gate.children) {
          if (child.kind === "gate") renderGate(child.name, depth + 1);
          else lines.push("  ".repeat(depth + 1) + child.name + " [" + child.kind + "]");
        }
      }
      renderGate(topology.root_gate.name, 0);
      return lines.join("\n");
    }
    if (command.kind === "block-list") {
      const blocks = await listBlocks(command.system);
      return blocks.length ? blocks.map((block) => block.name + " [" + block.model_type + "] TTF/TBF=" + block.ttf.length).join("\n") : "Nenhum bloco cadastrado.";
    }
    if (command.kind === "gate-list") {
      const gates = await listGates(command.system);
      return gates.length ? gates.map((gate) => gate.name + " [" + gate.type + (gate.type === "koon" ? " k=" + gate.k : "") + "]").join("\n") : "Nenhum gate cadastrado.";
    }
    if (command.kind === "mode-list") {
      const modes = await listFailureModes(command.system, command.block);
      return modes.length ? modes.map((mode) => mode.name + " TTF=" + mode.ttf.length + " suspensões=" + mode.suspended.length).join("\n") : "Nenhum modo cadastrado.";
    }
    if (command.kind === "list") {
      const [blocks, gates, topology] = await Promise.all([
        listBlocks(system), listGates(system), getTopology(system, { expanded: false }).catch(() => null),
      ]);
      const gateLines = gates.map((gate) => {
        const children = topology?.gates[gate.name]?.children.map((child) => child.name).join(", ") || "sem entradas";
        return "  " + gate.name + " (" + gate.type + (gate.type === "koon" ? " k=" + gate.k : "") + "): " + children;
      });
      const blockLines = blocks.map((block) => "  " + block.name + " (" + block.model_type + ", " + block.ttf.length + " TTF/TBF)");
      return ["Gates (" + gates.length + "):", ...gateLines, "Blocos (" + blocks.length + "):", ...blockLines].join("\n");
    }

    const targetSystem = "system" in command && command.system ? command.system : system;
    if (targetSystem !== system) throw new Error("Abra o sistema " + targetSystem + " no editor para executar este comando.");
    if (command.kind === "calc" || command.kind === "summary") {
      setAnalysisTime(String(command.time));
      const completed = command.kind === "calc"
        ? await runAnalysis("calc", command.time, () => runCalc(system, command.time, command.bx ?? 10))
        : await runAnalysis("summary", command.time, () => getSummary(system, command.time));
      if (!completed) throw new Error("Análise não concluída. Consulte a mensagem do editor.");
      return (command.kind === "calc" ? "Cálculo" : "Resumo") + " concluído para t=" + formatHours(command.time) + ".";
    }

    setError("");
    setTopologyWarning("");
    setIsBusy(true);
    const dataOnlyBlockCommand = command.kind === "block-append-ttf" || command.kind === "block-append-suspended" || command.kind === "block-update-observations";
    if (direct && !dataOnlyBlockCommand && command.kind !== "mode-append" && command.kind !== "mode") {
      setIsBusy(false);
      throw new Error("Neste modo, altere a estrutura diretamente no canvas.");
    }
    const commandInterpretation: "canvas" | "graph" =
      direct || dataOnlyBlockCommand || command.kind === "mode-append"
        ? canvasInterpretation
        : ("cliSyntax" in command && command.cliSyntax) || ("system" in command && Boolean(command.system))
          ? "graph" : canvasInterpretation;
    try {
      let message = "";
      if (command.kind === "gate") {
        const gates = await listGates(system);
        const previous = command.cliSyntax
          ? null
          : command.after || (gates.length ? (await getTopology(system, { expanded: false })).root_gate.name : null);
        if (previous && !gates.some((gate) => gate.name === previous)) throw new Error("Gate " + previous + " não existe.");
        if (!command.cliSyntax && !previous && gates.length) throw new Error("Há gates sem raiz. Informe after=<gate> para posicionar o novo gate.");
        const created = await createGate(system, { name: command.name, type: command.gateType, k: command.k });
        if (previous) await insertGateAfter(system, previous, created.name);
        else if (!command.cliSyntax) await connectGateToSystem(system, created.name);
        const sourceNode = previous ? nodes.find((node) => node.id === "gate:" + previous) : undefined;
        const createdNode = gateToNode(
          created,
          previous ? nextGatePositionAfter(sourceNode, nodes.length) : firstSystemChildPosition(nodes),
        );
        const nextNodes = [...nodes, createdNode];
        const nextEdges = previous ? addUniqueEdge(edges, "gate:" + previous, createdNode.id) : edges;
        await saveCanvas(system, flowToCanvas(nextNodes, nextEdges, reactFlow.getViewport(), commandInterpretation));
        message = command.cliSyntax
          ? "Gate " + created.name + " criado. Use rbd gate connect ou rbd gate root para ligá-lo."
          : previous ? "Gate " + created.name + " inserido após " + previous + "." : "Gate " + created.name + " criado como raiz.";
      } else if (command.kind === "block") {
        if (command.gate && !(await listGates(system)).some((gate) => gate.name === command.gate)) throw new Error("Gate " + command.gate + " não existe.");
        const created = await createBlock(system, {
          name: command.name,
          model_type: command.model,
          ttf: command.ttf,
          suspended: command.suspended,
          repair_times: command.repairTimes,
          repairable: command.repairable ?? command.model === "repairable_crow",
          repair_policy: command.repairPolicy ?? "perfect_repair",
          repair_effectiveness_q: command.cliSyntax ? command.q ?? null : 0,
          failure_process: command.failureProcess,
          repair_process: command.repairProcess,
          feasibility: command.feasibility ?? 0.5,
          r_max: command.rMax ?? 1,
          custo_pmm: command.custoPmm,
          codigo_bom: command.codigoBom,
        });
        if (command.gate) await connectBlockToGate(system, created.name, command.gate);
        message = command.gate ? "Bloco " + created.name + " criado em " + command.gate + "." : "Bloco " + created.name + " criado. Use rbd block connect para ligá-lo a um gate.";
      } else if (command.kind === "block-append-ttf" || command.kind === "block-append-suspended" || command.kind === "block-update-observations") {
        const block = (await listBlocks(system)).find((item) => item.name === command.block);
        if (!block) throw new Error("Bloco " + command.block + " não existe.");
        if (block.model_type === "failure_modes" || block.model_type === "repairable_failure_modes") {
          throw new Error("Este bloco usa modos de falha. Atualize os tempos de cada modo.");
        }
        if ((command.kind === "block-append-suspended" || (command.kind === "block-update-observations" && command.suspended))
            && block.model_type === "repairable_crow") {
          throw new Error("Bloco Crow-AMSAA não aceita suspensões.");
        }
        if (command.kind === "block-append-ttf") {
          const updated = await appendBlockTTF(system, command.block, command.ttf);
          message = command.ttf.length + " TTF(s) acrescentados a " + command.block + ". Total: " + updated.ttf.length + ".";
        } else if (command.kind === "block-append-suspended") {
          const updated = await appendBlockSuspended(system, command.block, command.suspended);
          message = command.suspended.length + " suspensão(ões) acrescentada(s) a " + command.block + ". Total: " + updated.suspended.length + ".";
        } else {
          const updated = await updateBlock(system, command.block, {
            ...block,
            ttf: command.ttf ?? block.ttf,
            suspended: command.suspended ?? block.suspended,
          });
          message = "Observações de " + command.block + " substituídas. TTF/TBF: " + updated.ttf.length + "; suspensões: " + updated.suspended.length + ".";
        }
      } else if (command.kind === "mode") {
        const block = (await listBlocks(system)).find((item) => item.name === command.block);
        if (!block) throw new Error("Bloco " + command.block + " não existe.");
        await createFailureMode(system, command.block, { name: command.name, ttf: command.ttf, suspended: command.suspended });
        message = "Modo " + command.name + " cadastrado em " + command.block + ".";
      } else if (command.kind === "mode-append") {
        const updated = await appendFailureModeTTF(system, command.block, command.name, command.ttf);
        message = command.ttf.length + " TTF(s) incluídos em " + command.name + ". Total: " + updated.ttf.length + ".";
      } else if (command.kind === "system-connect") {
        if (!(await listGates(system)).some((gate) => gate.name === command.gate)) throw new Error("Gate " + command.gate + " não existe.");
        await connectSystemToGate(system, command.child, command.gate);
        message = "Sistema " + command.child + " conectado a " + command.gate + ".";
      } else if (command.kind === "gate-root") {
        if (!(await listGates(system)).some((gate) => gate.name === command.gate)) throw new Error("Gate " + command.gate + " não existe.");
        await connectGateToSystem(system, command.gate);
        message = "Gate " + command.gate + " definido como raiz de " + system + ".";
      } else if (command.kind === "gate-connect") {
        const gates = await listGates(system);
        if (!gates.some((gate) => gate.name === command.source)) throw new Error("Gate " + command.source + " não existe.");
        if (command.targetType === "system") {
          if (command.target === system) await connectGateToSystem(system, command.source);
          else await connectSystemToGate(system, command.target, command.source);
        } else {
          if (!gates.some((gate) => gate.name === command.target)) throw new Error("Gate destino " + command.target + " não existe.");
          if (command.source === command.target) throw new Error("Um gate não pode ser conectado a ele mesmo.");
          await connectGateToGate(system, command.source, command.target);
          await saveCanvas(system, flowToCanvas(nodes, addUniqueEdge(edges, "gate:" + command.source, "gate:" + command.target), reactFlow.getViewport(), commandInterpretation));
        }
        message = "Gate " + command.source + " conectado a " + command.target + ".";
      } else if (command.kind === "connect") {
        const [blocks, gates] = await Promise.all([listBlocks(system), listGates(system)]);
        if (!gates.some((gate) => gate.name === command.target)) throw new Error("Gate destino " + command.target + " não existe.");
        if (blocks.some((block) => block.name === command.source)) await connectBlockToGate(system, command.source, command.target);
        else if (gates.some((gate) => gate.name === command.source)) {
          if (command.source === command.target) throw new Error("Um gate não pode ser conectado a ele mesmo.");
          const topology = await getTopology(system, { expanded: false }).catch(() => null);
          const pending = [command.source];
          const visited = new Set<string>();
          while (pending.length) {
            const current = pending.pop() as string;
            if (visited.has(current)) continue;
            visited.add(current);
            for (const child of topology?.gates[current]?.children ?? []) {
              if (child.kind !== "gate") continue;
              if (child.name === command.target) throw new Error("Conexão criaria um ciclo entre gates.");
              pending.push(child.name);
            }
          }
          await connectGateToGate(system, command.source, command.target);
          await saveCanvas(system, flowToCanvas(nodes, addUniqueEdge(edges, "gate:" + command.source, "gate:" + command.target), reactFlow.getViewport(), commandInterpretation));
        } else throw new Error("Origem " + command.source + " não existe.");
        message = command.source + " conectado a " + command.target + ".";
      }
      if (direct) await saveCurrentCanvas();
      clearResults();
      setSelectedNode(null);
      const refreshed = await loadEditor();
      if (!refreshed) throw new Error("Dados alterados, mas não foi possível atualizar o canvas.");
      if (!dataOnlyBlockCommand) {
        await saveRebuiltCanvas(refreshed, commandInterpretation);
      } else {
        setSelectedNode(refreshed.nodes.find((node) => node.id === "block:" + command.block) ?? null);
      }
      setCanvasInterpretation(commandInterpretation);
      setStatus(message);
      return message;
    } catch (error) {
      await loadEditor();
      const message = getErrorMessage(error);
      setError(message);
      throw new Error(message);
    } finally {
      setIsBusy(false);
    }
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

  async function runAnalysis(type: string, t: number | null, action: () => Promise<unknown>) {
    const generation = analysisGenerationRef.current;
    setError("");
    setIsBusy(true);
    try {
      await saveCurrentCanvas();
      const result = await action();
      if (generation !== analysisGenerationRef.current) return false;
      setResult(type, system, result);
      setStatus(t === null ? "Custo de longo prazo calculado." : `${type} executado em t=${formatHours(t)}.`);
      return true;
    } catch (err) {
      if (generation === analysisGenerationRef.current) setError(getErrorMessage(err));
      return false;
    } finally {
      if (generation === analysisGenerationRef.current) setIsBusy(false);
    }
  }

  function renameDirect(updated: Block | Gate) {
    if (!selectedNode) return;
    const next = directNode(updated, selectedNode.position);
    const replace = (id:string) => id===selectedNode.id ? next.id : id;
    const renamed = nodes.map(n=>n.id===selectedNode.id ? next : n);
    const links = edges.map(e=>wire(replace(e.source),replace(e.target)));
    setNodes(renamed);
    setEdges(links);
    setSelectedNode(next);
    void saveCanvas(system,flowToCanvas(renamed,links,reactFlow.getViewport(),canvasInterpretation))
      .catch(err=>setError(getErrorMessage(err)));
  }

  function handleBlockSaved(updatedBlock: Block) {
    setProfiles(prev=>prev.filter(b=>b.block!==updatedBlock.name && b.block!==selectedBlock?.name));
    clearResults();
    setLastMaintenanceParams(null);
    if (selectedBlock && updatedBlock.name !== selectedBlock.name) {
      if (direct) return renameDirect(updatedBlock);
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
    clearResults();
    if (selectedGate && updatedGate.name !== selectedGate.name) {
      if (direct) return renameDirect(updatedGate);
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
  const canSimplifyParallel = useMemo(() => direct && simplifyParallelLayer(nodes, edges, "junction:preview") !== null, [direct, nodes, edges]);
  const canvasNodes = useMemo(
    () =>
      nodes.map((node) => {
        if (node.type === "join") return { ...node, data: { ...node.data, inputCount: directGateInputCount(node.id, edges) } };
        if (node.type === "systemFrame" && node.data.entityType === "system") {
          return {
            ...node,
            data: { ...node.data, onAddGate: handleAddGateToSystem, addGateDisabled: isBusy },
          };
        }
        if ((node.type !== "gate" && node.type !== "gateFrame") || node.data.entityType !== "gate") return node;
        return {
          ...node,
          data: {
            ...node.data,
            addBlockDisabled: isBusy,
            onAddBlock: handleAddBlockToGate,
            addGateDisabled: isBusy,
            onAddGateFromGate: handleAddGateFromGate,
            onAddGateToGate: handleAddGateToGate,
            addGateSide: hasOutputGate(node.id, edges) ? null : "right" as const,
          },
        };
      }),
    [edges, handleAddBlockToGate, handleAddGateFromGate, handleAddGateToGate, handleAddGateToSystem, isBusy, nodes],
  );

  useEffect(() => {
    const updateViewport = () => setViewportSize({ width: window.innerWidth, height: window.innerHeight });
    window.addEventListener("resize", updateViewport);
    return () => window.removeEventListener("resize", updateViewport);
  }, []);

  useEffect(() => {
    try { window.localStorage.setItem("rbd-studio-properties-width", String(propertiesWidth)); } catch { /* Storage may be disabled. */ }
  }, [propertiesWidth]);

  useEffect(() => {
    try { window.localStorage.setItem("rbd-studio-console-height", String(consoleHeight)); } catch { /* Storage may be disabled. */ }
  }, [consoleHeight]);

  const paneStyle = {
    "--studio-right-width": `${isRightPanelVisible ? Math.min(propertiesWidth, maxPropertiesWidth) : 0}px`,
    "--studio-console-height": `${Math.min(consoleHeight, maxConsoleHeight)}px`,
  } as CSSProperties;

  return (
    <main style={paneStyle} className={["editor-page", !isPaletteOpen && isPaletteVisible ? "palette-collapsed" : "", !isPaletteVisible ? "left-hidden" : "", !isRightPanelVisible ? "right-hidden" : "", isConsoleOpen ? "bottom-open" : ""].filter(Boolean).join(" ")}>
      {isPaletteVisible && <Palette direct={direct} onCreate={handlePaletteCreate} onToggle={() => setIsPaletteOpen((current) => !current)} collapsed={!isPaletteOpen} disabled={isBusy || !system} />}

      <header className="editor-header studio-header">
        <div className="studio-identity">
          <Link to="/" className="studio-brand" aria-label="Voltar para sistemas"><Workflow size={24} /><strong>RBD Studio</strong></Link>
          <ChevronRight size={17} aria-hidden="true" />
          <h1 title={system}>{system}</h1>
        </div>
        <div className="studio-header-actions">
          <button type="button" onClick={() => void handleSave()} disabled={isBusy}><Save size={17} /> Salvar</button>
          <Link to="/" className="studio-header-link"><Home size={17} /> Sistemas</Link>
          <div className="editor-layout-controls" role="group" aria-label="Mostrar ou ocultar painéis do editor">
            <button type="button" aria-label={isPaletteVisible ? "Ocultar componentes" : "Mostrar componentes"} title="Componentes" aria-pressed={isPaletteVisible} onClick={() => setIsPaletteVisible((visible) => !visible)}><PanelLeft size={19} /></button>
            <button type="button" aria-label={isConsoleOpen ? "Ocultar terminal" : "Mostrar terminal"} title="Terminal" aria-pressed={isConsoleOpen} onClick={() => setIsConsoleOpen((open) => !open)}><PanelBottom size={19} /></button>
            <button type="button" aria-label={isRightPanelVisible ? "Ocultar propriedades" : "Mostrar propriedades"} title="Propriedades" aria-pressed={isRightPanelVisible} onClick={() => setIsRightPanelVisible((visible) => !visible)}><PanelRight size={19} /></button>
          </div>
        </div>
      </header>

      <section className="editor-main">
        <div className="studio-toolbar">
          <div className="studio-toolbar-main">
            <div className="studio-add-actions">
              <button type="button" onClick={() => void handlePaletteCreate("block")} disabled={isBusy}><Plus size={19} /> Ativo</button>
              {direct && <button type="button" onClick={() => void (canSimplifyParallel ? handleSimplifyParallel() : handleAddJunction())} disabled={isBusy} title={canSimplifyParallel ? "Reunir as ligações cruzadas em uma junção" : "Criar uma junção para ramos paralelos"}><GitMerge size={18} /> Junção</button>}
              <button type="button" onClick={() => void handlePaletteCreate("koon")} disabled={isBusy}><Settings2 size={18} /> Votação</button>
            </div>
            <label className="studio-mission-control">Missão (h)
              <input type="number" min="0.001" step="any" value={analysisTime} onChange={(event) => {setAnalysisTime(event.target.value);if(scenarioResult)clearResults()}} disabled={isBusy} placeholder="8760" />
            </label>
            <button className="studio-calculate" type="button" onClick={handleCalc} disabled={isBusy}><Activity size={18} /> {profiles.length?"Calcular cenário":"Calcular"}</button>
            <details className="studio-more">
              <summary>Mais análises</summary>
              <CanvasToolbar
                onBco={() => {
                  const hours = getAnalysisTime();
                  if (hours === null) return;
                  if (!canvasBlocks.length) {
                    setError("Inclua ativos antes de otimizar.");
                    return;
                  }
                  setBcoHours(hours);
                }}
                onSummary={handleSummary}
                onRga={() => setRgaOpen(true)}
                onSimulate={() => setIsRamDialogOpen(true)}
                onArincIC={() => setIsArincDialogOpen(true)}
                onMaintenanceCost={() => setIsMaintenanceDialogOpen(true)}
                onReport={handleReport}
                analysisTime={analysisTime}
                onAnalysisTimeChange={setAnalysisTime}
                isBusy={isBusy}
                reportIncludesRam={lastRamParams !== null}
                reportIncludesArinc={lastArincParams !== null}
              />
            </details>
          </div>
        </div>

        <div className="editor-messages">
          {direct && !error && <div className="direct-guide">Ligue Início aos ativos e termine em Fim. Use Junção para reunir ramos paralelos. Para votação, conecte cada ramo ao gate k/n e ajuste k em Propriedades. Arraste do ponto direito ao esquerdo; selecione um fio e pressione Delete para removê-lo.</div>}
          {error && <p className="form-error editor-message">{error}</p>}
          {topologyWarning && !error && <p className="warning-message editor-message">{topologyWarning}</p>}
        </div>

        <div className="flow-shell" ref={flowShellRef}>
          <div className="canvas-overline" aria-hidden="true"><span /> TOPOLOGIA DO SISTEMA</div>
          {status && !error && (
            <div className="canvas-toast" role="status">
              <CheckCircle2 size={17} aria-hidden="true" />
              <span>{status}</span>
              <button type="button" onClick={() => setStatus("")} aria-label="Fechar confirmação"><X size={15} /></button>
            </div>
          )}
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
            onEdgesChange={(changes)=>{
              if (direct && changes.some(c=>c.type==="remove")) clearResults();
              onEdgesChange(changes);
            }}
            deleteKeyCode={direct ? null : "Backspace"}
            onEdgeClick={()=>setSelectedNode(null)}
            nodesConnectable={!isBusy}
            nodesDraggable={!isBusy}
            edgesReconnectable={false}
            onConnect={(connection) => void handleConnect(connection)}
            onNodeClick={(_, node) => {
              if (node.data.entityType === "system" || node.data.entityType === "systemRef") {
                setSelectedNode(null);
                return;
              }
              setSelectedNode(node);
            }}
            onPaneClick={() => setSelectedNode(null)}
            onNodeDragStop={(_, draggedNode) => {
              const movedNodes = nodes.map((node) => node.id === draggedNode.id
                ? { ...node, position: draggedNode.position }
                : node);
              setIsBusy(true);
              void saveCanvas(system, flowToCanvas(movedNodes, edges, reactFlow.getViewport(), canvasInterpretation))
                .catch((err) => setError(getErrorMessage(err)))
                .finally(() => setIsBusy(false));
            }}
            onDrop={handlePaletteDrop}
            onDragOver={handlePaletteDragOver}
            defaultViewport={defaultViewport}
            fitView
          >
            <Background color="#c8d9ef" gap={16} size={1} />
            <Controls />
          </ReactFlow>
        </div>
        <section className="studio-summary" aria-label="Indicadores da missão">
          <div className="studio-summary-heading"><h2><Activity size={21} /> Indicadores da missão</h2>
            {direct && canSimplifyParallel && <button className="compact-button" type="button" disabled={isBusy} onClick={() => void handleSimplifyParallel()}>Simplificar ligações</button>}
            {direct && <button className="compact-button" type="button" disabled={isBusy} onClick={()=>{
              const arranged = organize(nodes, edges);
              setIsBusy(true);
              void saveCanvas(system, { ...flowToCanvas(arranged, edges, reactFlow.getViewport(), canvasInterpretation), viewport: null })
                .then(() => {
                  setNodes(arranged);
                  requestAnimationFrame(() => void reactFlow.fitView({ padding: 0.14, maxZoom: 1.3 }));
                })
                .catch((err) => setError(getErrorMessage(err)))
                .finally(() => setIsBusy(false));
            }}>Organizar</button>}
            {!direct && diagramTopology && !isBusy && nodes.length > 0 && (
              <button type="button" className="compact-button" onClick={editDirectly}>Editar livremente</button>
            )}<span>{canvasBlocks.length} ativos · {countGates(nodes)} gates</span></div>
          <div className="studio-summary-metrics">
            <div><span>{meanAvailability?"Disponibilidade média":availability!==null?"R sem restauração":"Referência da missão"}</span><strong>{missionMetric === null ? "—" : formatMissionPercent(missionMetric)}</strong></div>
            <div><span>Missão</span><strong>{typeof report?.T_missao==="number" ? formatHours(report.T_missao) : positiveNumber(analysisTime) ? formatHours(positiveNumber(analysisTime)!) : "—"}</strong></div>
            {ramFinal!==null?<div><span>A no fim da missão</span><strong>{formatMissionPercent(ramFinal)}</strong></div>:availability!==null?<div><span>Disponibilidade estimada</span><strong>{formatMissionPercent(availability)}</strong></div>:
            <div><span>Blocos</span><strong>{canvasBlocks.length}</strong></div>}
            {success!==null?<div><span>Sem interrupção</span><strong>{formatMissionPercent(success)}</strong></div>:
            <div><span>Resultado</span><strong>{missionMetric === null ? "Calcule para visualizar" : "Atualizado"}</strong></div>}
          </div>
        </section>
      </section>

      {isRightPanelVisible && <PaneResizeHandle
        axis="vertical"
        label="Redimensionar painel de propriedades"
        controls="studio-properties-panel"
        value={Math.min(propertiesWidth, maxPropertiesWidth)}
        min={MIN_PROPERTIES_WIDTH}
        max={maxPropertiesWidth}
        defaultValue={DEFAULT_PROPERTIES_WIDTH}
        onResize={setPropertiesWidth}
      />}
      {isRightPanelVisible && <aside className={direct ? "right-panel direct-mode" : "right-panel"} id="studio-properties-panel">
        <div className="studio-properties-heading"><Settings2 size={20} /><h2>Propriedades</h2></div>
        {!!profiles.length&&<ScenarioPanel bindings={profiles} busy={isBusy} report={scenarioResult} remove={removeProfile}/>}
        {selectedBlock ? (
          <ScenarioContext.Provider value={{block:selectedBlock.name,crow:selectedBlock.model_type==="repairable_crow",mission:positiveNumber(analysisTime)||1,apply:applyProfile}}>
          <BlockProperties
            system={system}
            block={selectedBlock}
            onSaved={handleBlockSaved}
            onDelete={handleDeleteBlock}
            onModesChanged={clearResults}
            gateNames={availableGateNames}
            currentGateName={selectedBlockGateName}
            onConnectToGate={(gateName) => void handleConnectBlockToGate(gateName)}
            connectionBusy={isBusy}
          />
          </ScenarioContext.Provider>
        ) : null}
        {selectedGate ? (
          <GateProperties
            system={system}
            gate={selectedGate}
            inputCount={selectedGateInputCount}
            direct={direct}
            onSaved={handleGateSaved}
            onDelete={handleDeleteGate}
            onWrapParallel={handleWrapGateInParallel}
            availableSeriesGates={nodes
              .filter((node) => node.data.entityType === "gate" && node.data.raw.name !== selectedGate.name && (node.data.raw as Gate).type === "series")
              .map((node) => (node.data.raw as Gate).name)}
            disabled={isBusy}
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
        {!selectedEntity && !systemInsert ? (
          <div className="studio-results-container">
            {selectedJunction ? <div className="junction-properties">
              <h3>Junção de ramos</h3>
              <p>Conecte as saídas de a e f ao ponto esquerdo. Do ponto direito, ligue b, c e d. A junção não representa um ativo adicional.</p>
              <button type="button" disabled={isBusy} onClick={() => void handleDeleteSelected()}>Excluir junção</button>
            </div> : <p>Selecione um ativo, gate ou junção no diagrama para editar suas propriedades.</p>}
            {!scenarioResult&&<ResultsPanel blocks={canvasBlocks} system={system} />}
          </div>
        ) : null}
      </aside>}
      {isConsoleOpen && <div className="studio-console-pane" id="studio-console-panel">
        <PaneResizeHandle
          axis="horizontal"
          label="Redimensionar terminal"
          controls="studio-console-panel"
          value={Math.min(consoleHeight, maxConsoleHeight)}
          min={MIN_CONSOLE_HEIGHT}
          max={maxConsoleHeight}
          defaultValue={DEFAULT_CONSOLE_HEIGHT}
          onResize={setConsoleHeight}
        />
        <CommandConsole system={system} open={isConsoleOpen} busy={isBusy} onClose={() => setIsConsoleOpen(false)} onExecute={executeCommand} />
      </div>}
      {bcoHours!==null && <BcoDialog key={system} system={system} hours={bcoHours}
        names={canvasBlocks.map(b=>b.name)} save={saveCurrentCanvas} close={()=>setBcoHours(null)}/>}
      {rgaOpen && <RgaDialog key={system} blocks={canvasBlocks} selected={selectedBlock?.name}
        onClose={() => setRgaOpen(false)} />}
      <MaintenanceCostDialog
        open={isMaintenanceDialogOpen}
        blocks={canvasBlocks}
        defaults={{
          block: (selectedBlock && supportsMaintenanceCost(selectedBlock) ? selectedBlock.name : "") || lastMaintenanceParams?.block || canvasBlocks.find(supportsMaintenanceCost)?.name || "",
        }}
        disabled={isBusy}
        onClose={() => setIsMaintenanceDialogOpen(false)}
        onRun={(params) => void handleMaintenanceCost(params)}
      />
      <ArincICDialog
        open={isArincDialogOpen}
        defaults={{
          t: positiveNumber(analysisTime) || lastArincParams?.t || 8760,
          mtbf_target: lastArincParams?.mtbf_target || 10000,
          f_max: lastArincParams?.f_max || 0.75,
        }}
        disabled={isBusy}
        onClose={() => setIsArincDialogOpen(false)}
        onRun={(params) => void handleArincIC(params)}
      />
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

function directGateInputCount(gateId: string, edges: Edge[]) {
  return new Set(edges.filter((edge) => edge.target === gateId && edge.source !== "terminal:start").map((edge) => edge.source)).size;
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
  return node.data.entityType === "block" || node.data.entityType === "gate" || node.data.entityType === "systemRef";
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

function readMissionMetric(value: unknown): number | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const result = value as Record<string, unknown>;
  const metrics = result.metrics && typeof result.metrics === "object" && !Array.isArray(result.metrics)
    ? result.metrics as Record<string, unknown> : {};
  if (typeof result.availability==="number" && typeof result.A_mean!=="number")
    return typeof result.R==="number" ? result.R : null;
  for (const candidate of [result.A_mean, result.R_sistema, result.R, metrics.value]) {
    if (typeof candidate === "number" && Number.isFinite(candidate)) return candidate;
  }
  return null;
}

function formatMissionPercent(value: number): string {
  return `${(value * 100).toFixed(3).replace(".", ",")}%`;
}
