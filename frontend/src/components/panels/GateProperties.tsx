import { useEffect, useState, type FormEvent } from "react";
import { updateGate } from "../../api/gates";
import { getErrorMessage } from "../../api/client";
import type { Gate } from "../../types/api";

type GatePropertiesProps = {
  system: string;
  gate: Gate;
  inputCount: number;
  onSaved: (gate: Gate) => void;
  onDelete: (gate: Gate) => void;
  onWrapParallel: (gate: Gate, otherGateName: string | null) => void;
  availableSeriesGates: string[];
  direct?: boolean;
  disabled?: boolean;
};

export function GateProperties({ system, gate, inputCount, onSaved, onDelete, onWrapParallel, availableSeriesGates, direct = false, disabled = false }: GatePropertiesProps) {
  const [name, setName] = useState(gate.name);
  const [type, setType] = useState<Gate["type"]>(gate.type);
  const [k, setK] = useState(String(gate.k));
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [parallelPartner, setParallelPartner] = useState("");

  useEffect(() => {
    setName(gate.name);
    setType(gate.type);
    setK(String(gate.k));
    setError("");
    setStatus("");
    setParallelPartner("");
  }, [gate]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextName = name.trim();
    if (!nextName) {
      setError("Nome do gate e obrigatorio.");
      return;
    }
    if (nextName.includes("/")) {
      setError("Nome do gate nao pode conter '/'.");
      return;
    }
    const parsedK = Number(k);
    if (!Number.isInteger(parsedK) || parsedK < 1) {
      setError("Informe um k inteiro maior ou igual a 1.");
      return;
    }
    setError("");
    setStatus("");
    setIsSaving(true);
    try {
      const updated = await updateGate(system, gate.name, { name: nextName, type, k: type === "koon" ? parsedK : 1 });
      onSaved(updated);
      setStatus("Gate atualizado. Execute uma análise para ver os novos resultados.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="panel-section gate-editor-panel">
      <div className="panel-editor-header">
        <div>
          <span className="panel-kicker">gate selecionado</span>
          <h3>{gate.name}</h3>
        </div>
        <button type="button" className="danger-action" disabled={disabled || isSaving} onClick={() => onDelete(gate)}>
          Excluir
        </button>
      </div>
      <form className="block-editor-form" onSubmit={handleSubmit}>
        <label>
          <span>Nome</span>
          <input value={name} onChange={(event) => setName(event.target.value)} disabled={isSaving} />
        </label>

        <label>
          <span>Tipo</span>
          <select value={type} onChange={(event) => setType(event.target.value as Gate["type"])} disabled={isSaving}>
            <option value="series">Série</option>
            <option value="parallel">Paralelo</option>
            <option value="koon">Votação (k de n)</option>
          </select>
        </label>
        <div className="form-grid-2">
          <label>
            <span>k · votos necessários</span>
            <input
              type="number"
              min="1"
              step="1"
              value={type === "koon" ? k : "1"}
              onChange={(event) => setK(event.target.value)}
              disabled={isSaving || type !== "koon"}
            />
          </label>
          <label>
            <span>n · entradas ligadas</span>
            <input type="number" value={inputCount} disabled />
          </label>
        </div>
        {type === "koon" ? (
          <div className="vote-guide" role="status">
            <strong>{Number.isInteger(Number(k)) && Number(k) >= 1 && inputCount >= Number(k)
              ? `${k} de ${inputCount} · pronto para calcular`
              : `${k || "?"} de ${inputCount} · aguardando entradas`}</strong>
            {direct ? (
              <p>Ligue Início aos ativos de cada ramo. Arraste a saída de cada ramo até a entrada deste gate e ligue a saída do gate ao próximo ativo ou a Fim. Cada ramo conta como um voto; por exemplo, 2 de 3 funciona quando pelo menos 2 dos 3 ramos funcionam.</p>
            ) : (
              <p>n é a quantidade de blocos e subsistemas conectados a este gate. Defina k e adicione as entradas até n ser maior ou igual a k.</p>
            )}
            {Number.isInteger(Number(k)) && Number(k) > inputCount && <p>Faltam {Number(k) - inputCount} {Number(k) - inputCount === 1 ? "entrada" : "entradas"} para esta votação.</p>}
          </div>
        ) : null}
        {error ? <p className="form-error">{error}</p> : null}
        {status && !error ? <p className="status-message">{status}</p> : null}
        <button type="submit" className="primary-action" disabled={disabled || isSaving}>
          Salvar gate
        </button>
      </form>
      <div className="gate-parallel-action">
        <label>
          <span>Outro ramo em paralelo</span>
          <select value={parallelPartner} onChange={(event) => setParallelPartner(event.target.value)} disabled={disabled || isSaving}>
            <option value="">Criar novo gate série</option>
            {availableSeriesGates.map((name) => <option key={name} value={name}>{name} (existente)</option>)}
          </select>
        </label>
        <button type="button" className="secondary-action" disabled={disabled || isSaving} onClick={() => onWrapParallel(gate, parallelPartner || null)}>
          Colocar gates em paralelo
        </button>
        <p className="muted small">Preserva os componentes dos gates. Gates existentes devem ser irmãos ou estar soltos.</p>
      </div>
    </section>
  );
}
