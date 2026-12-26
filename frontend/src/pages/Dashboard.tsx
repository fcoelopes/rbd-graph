import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useNavigate } from "react-router-dom";
import { connectBlockToGate, createBlock } from "../api/blocks";
import { connectGateToGate, connectGateToSystem, createGate } from "../api/gates";
import { createSystem, deleteSystem, listSystems, updateSystem } from "../api/systems";
import { getErrorMessage } from "../api/client";
import { useAuthStore } from "../store/auth";
import { useResultsStore } from "../store/results";
import { logout as revokeSession } from "../api/auth";
import type { BlockCreatePayload, Gate, System } from "../types/api";

export function Dashboard() {
  const navigate = useNavigate();
  const { username, logout } = useAuthStore();
  const clearResults = useResultsStore((state) => state.clear);
  const [systems, setSystems] = useState<System[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [templateCreating, setTemplateCreating] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");

  async function loadSystems() {
    setError("");
    setIsLoading(true);
    try {
      setSystems(await listSystems());
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsLoading(false);
    }
  }

  async function handleCreateEmptySystem() {
    if (isCreating) return;
    const name = nextSystemName("RBD", systems);
    setError("");
    setIsCreating(true);
    try {
      const created = await createSystem(name);
      setSystems((items) => {
        const withoutDuplicate = items.filter((item) => item.name !== created.name);
        return [...withoutDuplicate, created].sort((a, b) => a.name.localeCompare(b.name));
      });
      clearResults();
      navigate(`/systems/${encodeURIComponent(created.name)}`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsCreating(false);
    }
  }

  async function handleDelete(name: string) {
    try {
      await deleteSystem(name);
      setSystems((items) => items.filter((item) => item.name !== name));
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  async function handleRename(system: System) {
    const name = renameValue.trim();
    if (!name || name === system.name) {
      setRenamingId(null);
      return;
    }
    try {
      const updated = await updateSystem(system.name, name);
      setSystems((items) =>
        items
          .map((item) => (item.id === updated.id ? updated : item))
          .sort((a, b) => a.name.localeCompare(b.name)),
      );
      setRenamingId(null);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  async function handleCreateTemplate(template: EquipmentTemplate) {
    if (templateCreating) return;
    setError("");
    setTemplateCreating(template.id);
    try {
      const name = nextSystemName(template.systemPrefix, systems);
      const created = await createSystem(name);
      await buildTemplateSystem(created.name, template);
      setSystems((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      clearResults();
      navigate(`/systems/${encodeURIComponent(created.name)}`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setTemplateCreating(null);
    }
  }

  useEffect(() => {
    void loadSystems();
  }, []);

  return (
    <main className="dashboard-page">
      <header className="topbar">
        <div>
          <p className="eyebrow">workspace</p>
          <h1>Sistemas</h1>
          <p className="muted">Selecione um RBD ou crie um novo estudo.</p>
        </div>
        <div className="user-area">
          <span className="user-pill">{username}</span>
          <button type="button" onClick={() => void revokeSession().finally(logout)}>
            Sair
          </button>
        </div>
      </header>

      <section className="dashboard-command">
        <div>
          <p className="eyebrow">novo estudo</p>
          <h2>Sistema RBD vazio</h2>
        </div>
        <button type="button" className="primary-action" onClick={() => void handleCreateEmptySystem()} disabled={isCreating}>
          {isCreating ? "Criando..." : "Criar sistema RBD"}
        </button>
      </section>

      <section className="template-strip" aria-label="Templates de equipamentos">
        <div>
          <p className="eyebrow">templates</p>
          <h2>Exemplos de equipamentos</h2>
        </div>
        <div className="template-actions">
          {equipmentTemplates.map((template) => (
            <button
              type="button"
              key={template.id}
              onClick={() => void handleCreateTemplate(template)}
              disabled={templateCreating !== null}
            >
              {templateCreating === template.id ? "Criando..." : template.label}
            </button>
          ))}
        </div>
      </section>

      {error && <p className="form-error">{error}</p>}
      {isLoading ? <p className="muted">Carregando sistemas...</p> : null}

      {!isLoading && systems.length === 0 ? (
        <section className="empty-state">
          <h2>Nenhum sistema ainda</h2>
          <p>Crie um sistema para iniciar o editor RBD.</p>
        </section>
      ) : null}

      <section className="system-grid">
        {systems.map((system) => (
          <article className="system-card" key={system.id}>
            <div className="system-card-header">
              <span className="system-icon">RBD</span>
              {renamingId === system.id ? (
                <form
                  className="rename-system-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void handleRename(system);
                  }}
                >
                  <input value={renameValue} onChange={(event) => setRenameValue(event.target.value)} autoFocus />
                  <button type="submit">OK</button>
                </form>
              ) : (
                <h2>{system.name}</h2>
              )}
            </div>
            <p className="muted">Metricas aparecem apos o primeiro calculo.</p>
            <div className="system-meta">
              <span>R(t) pendente</span>
              <span>Canvas pronto</span>
            </div>
            <div className="card-actions">
              <Link className="primary-link" to={`/systems/${encodeURIComponent(system.name)}`}>Abrir</Link>
              <button
                type="button"
                onClick={() => {
                  setRenamingId(system.id);
                  setRenameValue(system.name);
                }}
              >
                Renomear
              </button>
              <button type="button" onClick={() => void handleDelete(system.name)}>
                Deletar
              </button>
            </div>
          </article>
        ))}
      </section>
    </main>
  );
}

type EquipmentTemplate = {
  id: string;
  label: string;
  systemPrefix: string;
  rootGate: GateSpec;
  gates: GateSpec[];
  blocks: Array<BlockCreatePayload & { gate: string }>;
  gateLinks: Array<{ gate: string; target: string }>;
};

type GateSpec = {
  name: string;
  type: Gate["type"];
  k?: number;
};

const equipmentTemplates: EquipmentTemplate[] = [
  {
    id: "motor-pump",
    label: "Moto-bomba",
    systemPrefix: "TPL_MOTOBOMBA",
    rootGate: { name: "SISTEMA_MOTOBOMBA", type: "series" },
    gates: [
      { name: "ACIONAMENTO", type: "series" },
      { name: "TRANSMISSAO", type: "series" },
      { name: "BOMBA_CENTRIFUGA", type: "series" },
      { name: "VEDACAO_LUBRIFICACAO", type: "series" },
    ],
    gateLinks: [
      { gate: "ACIONAMENTO", target: "SISTEMA_MOTOBOMBA" },
      { gate: "TRANSMISSAO", target: "SISTEMA_MOTOBOMBA" },
      { gate: "BOMBA_CENTRIFUGA", target: "SISTEMA_MOTOBOMBA" },
      { gate: "VEDACAO_LUBRIFICACAO", target: "SISTEMA_MOTOBOMBA" },
    ],
    blocks: [
      block("MOTOR_ELETRICO", "ACIONAMENTO", [6200, 7100, 8300, 9400, 10100, 11800]),
      block("PAINEL_PARTIDA_INVERSOR", "ACIONAMENTO", [5400, 6900, 7600, 8800, 9700, 10900]),
      block("ACOPLAMENTO_ELASTICO", "TRANSMISSAO", [8200, 9100, 10400, 11900, 13100, 15000]),
      block("ALINHAMENTO_BASE", "TRANSMISSAO", [9300, 11200, 12800, 14000, 15800, 17100]),
      block("CARCACA_VOLUTA", "BOMBA_CENTRIFUGA", [18000, 21000, 24000, 27000, 31000, 35000]),
      block("ROTOR_IMPULSOR", "BOMBA_CENTRIFUGA", [7600, 8400, 9800, 11200, 12600, 14500]),
      block("MANCAIS_BOMBA", "BOMBA_CENTRIFUGA", [5200, 6100, 7200, 8400, 9600, 10800]),
      block("SELO_MECANICO", "VEDACAO_LUBRIFICACAO", [2600, 3100, 3700, 4500, 5200, 6100]),
      block("SISTEMA_LUBRIFICACAO", "VEDACAO_LUBRIFICACAO", [4800, 5700, 6800, 7900, 9300, 10600]),
    ],
  },
  {
    id: "compressor",
    label: "Compressor",
    systemPrefix: "TPL_COMPRESSOR",
    rootGate: { name: "SISTEMA_COMPRESSOR", type: "series" },
    gates: [
      { name: "ACIONAMENTO_COMPRESSOR", type: "series" },
      { name: "TREM_COMPRESSAO", type: "series" },
      { name: "VALVULAS_PROCESSO", type: "series" },
      { name: "AUXILIARES", type: "series" },
      { name: "PROTECOES_CONTROLE", type: "series" },
    ],
    gateLinks: [
      { gate: "ACIONAMENTO_COMPRESSOR", target: "SISTEMA_COMPRESSOR" },
      { gate: "TREM_COMPRESSAO", target: "SISTEMA_COMPRESSOR" },
      { gate: "VALVULAS_PROCESSO", target: "SISTEMA_COMPRESSOR" },
      { gate: "AUXILIARES", target: "SISTEMA_COMPRESSOR" },
      { gate: "PROTECOES_CONTROLE", target: "SISTEMA_COMPRESSOR" },
    ],
    blocks: [
      block("MOTOR_PRINCIPAL", "ACIONAMENTO_COMPRESSOR", [6800, 7900, 9100, 10300, 11600, 13200]),
      block("ACOPLAMENTO_REDUTOR", "ACIONAMENTO_COMPRESSOR", [7400, 8800, 9900, 11200, 13000, 14900]),
      block("CILINDRO_COMPRESSAO", "TREM_COMPRESSAO", [9000, 10500, 12400, 14100, 16000, 18300]),
      block("PISTAO_ANEIS", "TREM_COMPRESSAO", [4300, 5200, 6100, 7300, 8600, 9800]),
      block("MANCAIS_VIRABREQUIM", "TREM_COMPRESSAO", [6100, 7200, 8400, 9900, 11400, 13100]),
      block("VALVULA_SUCCAO", "VALVULAS_PROCESSO", [3500, 4200, 5100, 6200, 7400, 8600]),
      block("VALVULA_DESCARGA", "VALVULAS_PROCESSO", [3300, 4100, 4900, 5900, 7000, 8300]),
      block("SISTEMA_LUBRIFICACAO", "AUXILIARES", [4800, 5600, 6900, 8100, 9400, 11100]),
      block("SISTEMA_RESFRIAMENTO", "AUXILIARES", [5200, 6300, 7600, 8800, 10200, 11900]),
      block("PRESSOSTATOS_TRANSMISSORES", "PROTECOES_CONTROLE", [5800, 6800, 7900, 9300, 10800, 12400]),
      block("PAINEL_CONTROLE_INTERTRAVAS", "PROTECOES_CONTROLE", [6400, 7600, 9000, 10500, 12100, 14000]),
    ],
  },
];

function block(name: string, gate: string, ttf: number[]): BlockCreatePayload & { gate: string } {
  return {
    name,
    gate,
    model_type: "non_repairable",
    ttf,
    suspended: [],
    repairable: false,
    repair_times: [],
    repair_policy: "perfect_repair",
    repair_effectiveness_q: 0,
    feasibility: 0.5,
    r_max: 1,
  };
}

async function buildTemplateSystem(system: string, template: EquipmentTemplate) {
  await createGate(system, template.rootGate);
  await connectGateToSystem(system, template.rootGate.name);

  for (const gate of template.gates) {
    await createGate(system, gate);
  }
  for (const link of template.gateLinks) {
    await connectGateToGate(system, link.gate, link.target);
  }
  for (const { gate, ...payload } of template.blocks) {
    const created = await createBlock(system, payload);
    await connectBlockToGate(system, created.name, gate);
  }
}

function nextSystemName(prefix: string, systems: System[]) {
  const names = new Set(systems.map((system) => system.name));
  if (!names.has(prefix)) return prefix;
  for (let index = 2; index < 1000; index += 1) {
    const candidate = `${prefix}_${String(index).padStart(2, "0")}`;
    if (!names.has(candidate)) return candidate;
  }
  return `${prefix}_${Date.now()}`;
}
