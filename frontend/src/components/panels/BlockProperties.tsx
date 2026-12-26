import { useEffect, useState } from "react";
import { updateBlock, type BlockUpdatePayload } from "../../api/blocks";
import { getErrorMessage } from "../../api/client";
import type { Block, BlockModelType } from "../../types/api";

type BlockPropertiesProps = {
  system: string;
  block: Block;
  onSaved: (block: Block) => void;
  onDelete: (block: Block) => void;
};

const modelOptions: Array<{
  value: BlockModelType;
  label: string;
  description: string;
  repairLabel: string;
}> = [
  {
    value: "non_repairable",
    label: "Nao reparavel",
    description: "Falhas independentes ajustadas por distribuicao de vida. Usa TTF e nao considera retorno ao servico.",
    repairLabel: "Sem reparo",
  },
  {
    value: "replaceable",
    label: "Substituivel",
    description: "Falha por vida ajustada e retorno por troca/reposicao. Usa TTF e TTR.",
    repairLabel: "Reposicao / TTR",
  },
  {
    value: "failure_modes",
    label: "Modos de falha",
    description: "Falha por modos concorrentes. Sem reparo no calculo de confiabilidade.",
    repairLabel: "Sem reparo",
  },
  {
    value: "repairable_crow",
    label: "Reparavel Crow-AMSAA",
    description: "Historico de falhas reparaveis modelado por Crow-AMSAA/Power Law. Usa TBF e TTR.",
    repairLabel: "Reparavel / TTR",
  },
  {
    value: "repairable_failure_modes",
    label: "Modos de falha reparaveis",
    description: "Modos concorrentes com processo de restauracao. Usa modos de falha e TTR.",
    repairLabel: "Modos + TTR",
  },
];

const repairPolicies = ["perfect_repair", "minimal_repair", "imperfect_kijima_i", "imperfect_kijima_ii"];

export function BlockProperties({ system, block, onSaved, onDelete }: BlockPropertiesProps) {
  const [form, setForm] = useState(() => blockToForm(block));
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const selectedModel = modelOption(form.model_type);
  const hasRepairProcess = modelHasRepairProcess(form.model_type);

  useEffect(() => {
    setForm(blockToForm(block));
    setError("");
    setStatus("");
  }, [block]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setStatus("");

    let payload: BlockUpdatePayload;
    try {
      payload = formToPayload(form);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dados invalidos.");
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updateBlock(system, block.name, payload);
      onSaved(updated);
      setStatus("Bloco atualizado.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="panel-section block-editor-panel">
      <div className="panel-editor-header">
        <div>
          <span className="panel-kicker">bloco selecionado</span>
          <h3>{block.name}</h3>
        </div>
        <button type="button" className="danger-action" onClick={() => onDelete(block)} disabled={isSaving}>
          Excluir
        </button>
      </div>

      <form className="block-editor-form" onSubmit={handleSubmit}>
        <label>
          <span>Nome</span>
          <input value={form.name} onChange={(event) => setField("name", event.target.value)} disabled={isSaving} />
        </label>

        <label>
          <span>Tipo de comportamento</span>
          <select value={form.model_type} onChange={(event) => setField("model_type", event.target.value)}>
            {modelOptions.map((modelType) => (
              <option value={modelType.value} key={modelType.value}>{modelType.label}</option>
            ))}
          </select>
        </label>

        <div className="model-help">
          <strong>{selectedModel.label}</strong>
          <span>{selectedModel.description}</span>
        </div>

        <div className="derived-fields">
          <span>Falha: {expectedFailureProcess(form.model_type)}</span>
          <span>Reparo: {safeExpectedRepairProcess(form)}</span>
          <span>Uso: {selectedModel.repairLabel}</span>
        </div>

        <label>
          <span>{form.model_type === "repairable_crow" ? "TBF (h)" : "TTF (h)"}</span>
          <textarea
            value={form.ttf}
            onChange={(event) => setField("ttf", event.target.value)}
            rows={3}
            placeholder="5200, 4800, 4400"
          />
        </label>

        {form.model_type !== "repairable_crow" ? (
          <label>
            <span>Suspensoes (h)</span>
            <textarea
              value={form.suspended}
              onChange={(event) => setField("suspended", event.target.value)}
              rows={2}
              placeholder="Itens censurados, separados por virgula"
            />
          </label>
        ) : null}

        {hasRepairProcess ? (
          <>
            <label>
              <span>Tempos de reparo / TTR (h)</span>
              <textarea
                value={form.repair_times}
                onChange={(event) => setField("repair_times", event.target.value)}
                rows={3}
                placeholder="8, 12, 10"
              />
            </label>

            <label>
              <span>Politica de reparo</span>
              <select value={form.repair_policy} onChange={(event) => setField("repair_policy", event.target.value)}>
                {repairPolicies.map((policy) => (
                  <option value={policy} key={policy}>{policy}</option>
                ))}
              </select>
            </label>

            <label>
              <span>Efetividade q</span>
              <input
                type="number"
                min="0"
                max="1"
                step="0.01"
                value={form.repair_effectiveness_q}
                onChange={(event) => setField("repair_effectiveness_q", event.target.value)}
              />
            </label>
          </>
        ) : null}

        <div className="form-grid-2">
          <label>
            <span>Feasibility</span>
            <input
              type="number"
              min="0"
              max="0.999"
              step="0.01"
              value={form.feasibility}
              onChange={(event) => setField("feasibility", event.target.value)}
            />
          </label>
          <label>
            <span>R max</span>
            <input
              type="number"
              min="0.001"
              max="1"
              step="0.001"
              value={form.r_max}
              onChange={(event) => setField("r_max", event.target.value)}
            />
          </label>
        </div>

        <div className="form-grid-2">
          <label>
            <span>Custo PMM</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={form.custo_pmm}
              onChange={(event) => setField("custo_pmm", event.target.value)}
              placeholder="Opcional"
            />
          </label>
          <label>
            <span>Codigo BOM</span>
            <input value={form.codigo_bom} onChange={(event) => setField("codigo_bom", event.target.value)} />
          </label>
        </div>

        {error && <p className="form-error">{error}</p>}
        {status && !error && <p className="status-message">{status}</p>}

        <button type="submit" className="primary-action" disabled={isSaving}>
          {isSaving ? "Salvando..." : "Salvar bloco"}
        </button>
      </form>
    </section>
  );

  function setField(field: keyof BlockForm, value: string | boolean) {
    setForm((current) => ({ ...current, [field]: value }));
  }
}

type BlockForm = {
  name: string;
  model_type: string;
  ttf: string;
  suspended: string;
  repair_times: string;
  repair_policy: string;
  repair_effectiveness_q: string;
  feasibility: string;
  r_max: string;
  custo_pmm: string;
  codigo_bom: string;
};

function blockToForm(block: Block): BlockForm {
  return {
    name: block.name,
    model_type: block.model_type,
    ttf: block.ttf.join(", "),
    suspended: block.suspended.join(", "),
    repair_times: block.repair_times.join(", "),
    repair_policy: block.repair_policy,
    repair_effectiveness_q: String(block.repair_effectiveness_q ?? 0),
    feasibility: String(block.feasibility),
    r_max: String(block.r_max),
    custo_pmm: block.custo_pmm === null ? "" : String(block.custo_pmm),
    codigo_bom: block.codigo_bom || "",
  };
}

function formToPayload(form: BlockForm): BlockUpdatePayload {
  const repairable = form.model_type === "repairable_crow";
  const hasRepairProcess = modelHasRepairProcess(form.model_type);
  const repairTimes = hasRepairProcess ? parseNumberList(form.repair_times, "Tempos de reparo") : [];
  const name = form.name.trim();
  if (!name) throw new Error("Nome do bloco e obrigatorio.");
  if (name.includes("/")) throw new Error("Nome do bloco nao pode conter '/'.");
  return {
    name,
    model_type: form.model_type as BlockModelType,
    failure_process: expectedFailureProcess(form.model_type),
    repair_process: expectedRepairProcess(form.model_type, repairable, repairTimes),
    repairable,
    ttf: parseNumberList(form.ttf, "TTF/TBF"),
    suspended: form.model_type === "repairable_crow" ? [] : parseNumberList(form.suspended, "Suspensoes"),
    repair_times: repairTimes,
    repair_policy: hasRepairProcess ? form.repair_policy : "perfect_repair",
    repair_effectiveness_q: hasRepairProcess ? parseRequiredNumber(form.repair_effectiveness_q, "Efetividade q") : 0,
    feasibility: parseRequiredNumber(form.feasibility, "Feasibility"),
    r_max: parseRequiredNumber(form.r_max, "R max"),
    custo_pmm: form.custo_pmm.trim() ? parseRequiredNumber(form.custo_pmm, "Custo PMM") : null,
    codigo_bom: form.codigo_bom.trim() || null,
  };
}

function expectedFailureProcess(modelType: string) {
  if (modelType === "repairable_crow") return "crow_amsaa";
  if (modelType === "failure_modes" || modelType === "repairable_failure_modes") return "competing_modes";
  return "fitted_lifetime";
}

function safeExpectedRepairProcess(form: BlockForm) {
  try {
    const repairable = form.model_type === "repairable_crow";
    const repairTimes = modelHasRepairProcess(form.model_type) ? parseNumberList(form.repair_times, "Tempos de reparo") : [];
    return expectedRepairProcess(form.model_type, repairable, repairTimes);
  } catch {
    return "-";
  }
}

function modelOption(modelType: string) {
  return modelOptions.find((option) => option.value === modelType) ?? modelOptions[0];
}

function modelHasRepairProcess(modelType: string) {
  return modelType === "replaceable" || modelType === "repairable_crow" || modelType === "repairable_failure_modes";
}

function expectedRepairProcess(modelType: string, repairable: boolean, repairTimes: number[]) {
  if ((modelType === "non_repairable" || modelType === "failure_modes") && !repairable) return "none";
  if (modelType === "replaceable" || modelType === "repairable_crow" || modelType === "repairable_failure_modes" || repairable) {
    if (repairTimes.length >= 2) return "fitted_ttr";
    if (repairTimes.length === 1) return "fixed_mttr";
    return "fallback_1h";
  }
  return "none";
}

function parseNumberList(value: string, label: string) {
  const trimmed = value.trim();
  if (!trimmed) return [];
  const values = trimmed.split(/[,\n;]/).map((part) => Number(part.trim())).filter((number) => !Number.isNaN(number));
  const expected = trimmed.split(/[,\n;]/).filter((part) => part.trim()).length;
  if (values.length !== expected || values.some((number) => number <= 0)) {
    throw new Error(`${label} deve conter apenas numeros maiores que zero.`);
  }
  return values;
}

function parseRequiredNumber(value: string, label: string) {
  const parsed = Number(value.replace(",", "."));
  if (!Number.isFinite(parsed)) {
    throw new Error(`${label} deve ser numerico.`);
  }
  return parsed;
}
