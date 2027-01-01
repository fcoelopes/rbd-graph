import { createFailureMode } from "../api/failureModes";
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
import type { System } from "../types/api";
import { equipmentTemplates, type EquipmentTemplate } from "../data/equipment-templates";
import { ArrowUpRight, Boxes, ChevronRight, FolderOpen, LogOut, Plus, Workflow } from "lucide-react";

export function Dashboard() {
  const navigate = useNavigate();
  const { username, logout } = useAuthStore();
  const clearResults = useResultsStore((state) => state.clear);
  const [systems, setSystems] = useState<System[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false);
  const [newSystemName, setNewSystemName] = useState("");
  const [createError, setCreateError] = useState("");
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
    const name = newSystemName.trim();
    if (!name) {
      setCreateError("Informe o nome do sistema.");
      return;
    }
    if (name.includes("/")) {
      setCreateError("O nome do sistema não pode conter '/'.");
      return;
    }
    if (systems.some((system) => system.name === name)) {
      setCreateError(`O sistema '${name}' já existe.`);
      return;
    }
    setCreateError("");
    setIsCreating(true);
    try {
      const created = await createSystem(name);
      setSystems((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      setIsCreateDialogOpen(false);
      clearResults();
      navigate(`/systems/${encodeURIComponent(created.name)}`);
    } catch (err) {
      setCreateError(getErrorMessage(err));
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
      <header className="dashboard-header">
        <div className="dashboard-brand"><Workflow size={23} aria-hidden="true" /><strong>RBD Studio</strong><ChevronRight size={17} aria-hidden="true" /><span>Sistemas</span></div>
        <div className="user-area">
          <span className="user-pill">{username}</span>
          <button type="button" onClick={() => void revokeSession().finally(logout)}>
            <LogOut size={16} aria-hidden="true" /> Sair
          </button>
        </div>
      </header>

      <div className="dashboard-content">
        <div className="dashboard-intro">
          <div><p className="eyebrow">ÁREA DE TRABALHO</p><h1>Sistemas</h1><p className="muted">Abra um diagrama existente ou comece um novo estudo de confiabilidade.</p></div>
          <span className="dashboard-count">{systems.length} {systems.length === 1 ? "sistema" : "sistemas"}</span>
        </div>

      <section className="dashboard-command">
        <div className="dashboard-command-copy">
          <span className="dashboard-command-icon"><Plus size={25} aria-hidden="true" /></span>
          <div><p className="eyebrow">NOVO ESTUDO</p><h2>Crie um sistema RBD</h2><p>Monte o diagrama, cadastre os ativos e explore as análises no editor.</p></div>
        </div>
        <div className="dashboard-command-actions">
          <button
            type="button"
            className="primary-action"
            onClick={() => {
              setNewSystemName("");
              setCreateError("");
              setIsCreateDialogOpen(true);
            }}
          >
            <Plus size={17} aria-hidden="true" /> Criar sistema
          </button>
        </div>
      </section>

      <section className="template-strip" aria-label="Templates de equipamentos e topologias">
        <div>
          <p className="eyebrow">COMECE COM UM MODELO</p>
          <h2>Exemplos prontos</h2>
          <p>Crie um sistema com a estrutura inicial preenchida.</p>
        </div>
        <div className="template-actions">
          {equipmentTemplates.map((template) => (
            <button
              type="button"
              key={template.id}
              title={template.description}
              onClick={() => void handleCreateTemplate(template)}
              disabled={templateCreating !== null}
            >
              {templateCreating === template.id ? "Criando..." : template.label}<ArrowUpRight size={15} aria-hidden="true" />
            </button>
          ))}
        </div>
      </section>

      {isCreateDialogOpen && (
        <div className="dialog-backdrop">
          <form
            className="parameter-dialog create-system-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-system-title"
            onSubmit={(event) => {
              event.preventDefault();
              void handleCreateEmptySystem();
            }}
          >
            <div className="parameter-dialog-header">
              <div>
                <p className="eyebrow">novo estudo</p>
                <h2 id="create-system-title">Criar sistema RBD</h2>
              </div>
              <button type="button" aria-label="Fechar" onClick={() => setIsCreateDialogOpen(false)} disabled={isCreating}>×</button>
            </div>
            <label className="create-system-field" htmlFor="new-system-name">
              Nome do sistema
              <input
                id="new-system-name"
                value={newSystemName}
                onChange={(event) => {
                  setNewSystemName(event.target.value);
                  setCreateError("");
                }}
                placeholder="Ex.: Sistema de bombeamento"
                autoComplete="off"
                autoFocus
                disabled={isCreating}
                aria-invalid={Boolean(createError)}
                aria-describedby={createError ? "create-system-error" : undefined}
              />
            </label>
            {createError && <p id="create-system-error" className="form-error" role="alert">{createError}</p>}
            <div className="parameter-dialog-actions">
              <button type="button" onClick={() => setIsCreateDialogOpen(false)} disabled={isCreating}>Cancelar</button>
              <button type="submit" className="primary-action" disabled={isCreating}>
                {isCreating ? "Criando..." : "Criar e abrir canvas"}
              </button>
            </div>
          </form>
        </div>
      )}

      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="dashboard-section-heading"><div><p className="eyebrow">BIBLIOTECA</p><h2>Seus sistemas</h2></div></div>
      {isLoading ? <p className="muted" role="status">Carregando sistemas...</p> : null}

      {!isLoading && systems.length === 0 ? (
        <section className="empty-state">
          <Boxes size={28} aria-hidden="true" /><h2>Nenhum sistema ainda</h2>
          <p>Crie um sistema para iniciar o editor RBD.</p>
        </section>
      ) : null}

      <section className="system-grid">
        {systems.map((system) => (
          <article className="system-card" key={system.id}>
            <div className="system-card-header">
              <span className="system-icon"><Boxes size={21} aria-hidden="true" /></span>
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
            <p className="muted">Diagrama de blocos de confiabilidade</p>
            <div className="system-meta">
              <span>RBD</span>
              <span>Editor e análises</span>
            </div>
            <div className="card-actions">
              <Link className="primary-link" to={`/systems/${encodeURIComponent(system.name)}`}><FolderOpen size={16} aria-hidden="true" /> Abrir sistema</Link>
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
      </div>
    </main>
  );
}

async function buildTemplateSystem(system: string, template: EquipmentTemplate) {
  await createGate(system, template.rootGate);
  await connectGateToSystem(system, template.rootGate.name);

  for (const gate of template.gates) {
    await createGate(system, gate);
  }
  for (const link of template.gateLinks) {
    await connectGateToGate(system, link.gate, link.target, link.position);
  }
  for (const { gate, position, modes, ...payload } of template.blocks) {
    const created = await createBlock(system, payload);
    for (const mode of modes ?? []) await createFailureMode(system, created.name, mode);
    await connectBlockToGate(system, created.name, gate, position);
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
