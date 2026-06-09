import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { register } from "../api/auth";
import { getErrorMessage } from "../api/client";
import { useAuthStore } from "../store/auth";

export function Register() {
  const navigate = useNavigate();
  const setSession = useAuthStore((state) => state.setSession);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setIsBusy(true);
    try {
      const data = await register(username, password);
      setSession(data.access_token, data.username);
      navigate("/");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-shell">
        <div className="auth-brand">
          <p className="eyebrow">rbd-graph</p>
          <h1>Crie uma bancada digital para seus sistemas RBD.</h1>
          <p>Organize sistemas, componentes, gates e resultados em uma interface tecnica e rastreavel.</p>
          <div className="auth-metrics">
            <span>Neo4j</span>
            <span>FastAPI</span>
            <span>React Flow</span>
          </div>
        </div>
        <form className="auth-panel" onSubmit={handleSubmit}>
          <p className="eyebrow">Novo acesso</p>
          <h2>Criar conta</h2>
          <label>
            Usuario
            <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
          </label>
          <label>
            Senha
            <input
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              type="password"
              autoComplete="new-password"
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" className="primary-action" disabled={isBusy}>
            {isBusy ? "Criando..." : "Criar conta"}
          </button>
          <Link to="/login" className="auth-link">Ja tenho conta</Link>
        </form>
      </section>
    </main>
  );
}
