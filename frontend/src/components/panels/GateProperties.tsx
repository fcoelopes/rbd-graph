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
};

export function GateProperties({ system, gate, inputCount, onSaved, onDelete }: GatePropertiesProps) {
  const [name, setName] = useState(gate.name);
  const [type, setType] = useState<Gate["type"]>(gate.type);
  const [k, setK] = useState(String(gate.k));
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    setName(gate.name);
    setType(gate.type);
    setK(String(gate.k));
    setError("");
    setStatus("");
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
    if (type === "koon" && inputCount > 0 && parsedK > inputCount) {
      setError(`Para este k/n, k deve ser menor ou igual a n (${inputCount}).`);
      return;
    }

    setError("");
    setStatus("");
    setIsSaving(true);
    try {
      const updated = await updateGate(system, gate.name, { name: nextName, type, k: type === "koon" ? parsedK : 1 });
      onSaved(updated);
      setStatus("Gate atualizado.");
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
        <button type="button" className="danger-action" onClick={() => onDelete(gate)}>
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
            <option value="series">series</option>
            <option value="parallel">parallel</option>
            <option value="koon">koon</option>
          </select>
        </label>
        <div className="form-grid-2">
          <label>
            <span>k</span>
            <input
              type="number"
              min="1"
              max={type === "koon" && inputCount > 0 ? inputCount : undefined}
              step="1"
              value={type === "koon" ? k : "1"}
              onChange={(event) => setK(event.target.value)}
              disabled={isSaving || type !== "koon"}
            />
          </label>
          <label>
            <span>n</span>
            <input type="number" value={inputCount} disabled />
          </label>
        </div>
        {type === "koon" ? <p className="muted small">n e calculado pelos blocos e subsistemas deste gate.</p> : null}
        {error ? <p className="form-error">{error}</p> : null}
        {status && !error ? <p className="status-message">{status}</p> : null}
        <button type="submit" className="primary-action" disabled={isSaving}>
          Salvar gate
        </button>
      </form>
    </section>
  );
}
