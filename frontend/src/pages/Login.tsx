import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getErrorMessage } from "../api/client";
import { login } from "../api/auth";
import { useAuthStore } from "../store/auth";

export function Login() {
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
      const data = await login(username, password);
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
          <h1>Confiabilidade visual para decisoes de manutencao.</h1>
          <p>
            Monte RBDs, rode analises e gere evidencias tecnicas em um fluxo unico para engenharia e PCM.
          </p>
          <div className="auth-metrics">
            <span>R(t)</span>
            <span>MTTF</span>
            <span>RAM</span>
          </div>
        </div>
        <form className="auth-panel" onSubmit={handleSubmit}>
          <p className="eyebrow">Acesso</p>
          <h2>Entrar</h2>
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
              autoComplete="current-password"
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" className="primary-action" disabled={isBusy}>
            {isBusy ? "Entrando..." : "Entrar"}
          </button>
          <Link to="/register" className="auth-link">Criar conta</Link>
        </form>
      </section>
    </main>
  );
}
