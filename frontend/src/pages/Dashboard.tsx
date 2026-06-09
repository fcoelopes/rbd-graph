import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { createSystem, deleteSystem, listSystems } from "../api/systems";
import { getErrorMessage } from "../api/client";
import { useAuthStore } from "../store/auth";
import type { System } from "../types/api";

export function Dashboard() {
  const { username, logout } = useAuthStore();
  const [systems, setSystems] = useState<System[]>([]);
  const [newName, setNewName] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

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

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!newName.trim()) return;
    try {
      const created = await createSystem(newName.trim());
      setSystems((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      setNewName("");
    } catch (err) {
      setError(getErrorMessage(err));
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

  useEffect(() => {
    void loadSystems();
  }, []);

  return (
    <main className="dashboard-page">
      <header className="topbar">
        <div>
          <p className="eyebrow">rbd-graph</p>
          <h1>Sistemas</h1>
        </div>
        <div className="user-area">
          <span>{username}</span>
          <button type="button" onClick={logout}>
            Sair
          </button>
        </div>
      </header>

      <form className="create-system" onSubmit={handleCreate}>
        <input
          value={newName}
          onChange={(event) => setNewName(event.target.value)}
          placeholder="Nome do novo sistema"
        />
        <button type="submit">Novo sistema</button>
      </form>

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
          <article className="system-card" key={system.name}>
            <h2>{system.name}</h2>
            <p className="muted">Metricas aparecem apos o primeiro calculo.</p>
            <div className="card-actions">
              <Link to={`/systems/${encodeURIComponent(system.name)}`}>Abrir</Link>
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
