import { useEffect, useState, type FormEvent } from "react";
import type { MaintenanceCostParams } from "../../api/analysis";
import type { Block } from "../../types/api";

type Props = {
  open: boolean;
  blocks: Block[];
  defaults: MaintenanceCostParams;
  disabled: boolean;
  onClose: () => void;
  onRun: (params: MaintenanceCostParams) => void;
};

export function MaintenanceCostDialog({ open, blocks, defaults, disabled, onClose, onRun }: Props) {
  const [block, setBlock] = useState(defaults.block);
  const [horizon, setHorizon] = useState(String(defaults.max_interval));

  useEffect(() => {
    if (!open) return;
    setBlock(defaults.block);
    setHorizon(String(defaults.max_interval));
  }, [open, defaults.block, defaults.max_interval]);

  if (!open) return null;

  const selected = blocks.find((item) => item.name === block);
  const preventiveCost = selected?.custo_pmm;
  const correctiveCost = selected?.corrective_cost;
  const costsReady = preventiveCost != null && preventiveCost > 0 &&
    correctiveCost != null && correctiveCost > preventiveCost;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const maxInterval = Number(horizon);
    if (!selected || !costsReady || !Number.isFinite(maxInterval) || maxInterval <= 0) return;
    onRun({
      block: selected.name,
      max_interval: maxInterval,
    });
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <form className="parameter-dialog" role="dialog" aria-modal="true" aria-labelledby="maintenance-dialog-title" onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}>
        <div className="parameter-dialog-header">
          <div><span className="panel-kicker">Substituição preventiva por idade</span><h2 id="maintenance-dialog-title">Custo ótimo</h2></div>
          <button type="button" aria-label="Fechar" onClick={onClose}>×</button>
        </div>
        <p className="muted">Selecione um bloco e o horizonte. O cálculo usa os custos salvos no formulário do bloco.</p>
        <div className="parameter-grid">
          <label><span>Bloco</span><select required value={block} onChange={(event) => setBlock(event.target.value)}><option value="">Selecione</option>{blocks.filter((item) => !item.model_type.startsWith("repairable")).map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label>
          <label><span>Horizonte máximo (h)</span><input type="number" min="0.001" step="any" required value={horizon} onChange={(event) => setHorizon(event.target.value)} /></label>
        </div>
        {selected && <p className={costsReady ? "muted" : "warning-message"}>
          PMM / preventivo (Cp): {preventiveCost ?? "não informado"} · Corretivo (Cf): {correctiveCost ?? "não informado"}.
          {!costsReady && " Salve no bloco um PMM positivo e um custo corretivo maior."}
        </p>}
        <div className="parameter-dialog-actions">
          <button type="button" onClick={onClose}>Cancelar</button>
          <button type="submit" className="primary-action" disabled={disabled || !costsReady}>Calcular custo</button>
        </div>
      </form>
    </div>
  );
}
