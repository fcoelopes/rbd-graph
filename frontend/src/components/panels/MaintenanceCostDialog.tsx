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

export function supportsMaintenanceCost(item: Block) {
  return item.model_type !== "repairable_failure_modes" &&
    ["perfect_repair", "imperfect_kijima_ii"].includes(item.repair_policy);
}

export function MaintenanceCostDialog({ open, blocks, defaults, disabled, onClose, onRun }: Props) {
  const [block, setBlock] = useState(defaults.block);

  useEffect(() => {
    if (!open) return;
    setBlock(defaults.block);
  }, [open, defaults.block]);

  if (!open) return null;

  const selected = blocks.find((item) => item.name === block);
  const preventiveCost = selected?.custo_pmm;
  const correctiveCost = selected?.corrective_cost;
  const costsReady = selected != null && supportsMaintenanceCost(selected) && preventiveCost != null && preventiveCost > 0 &&
    correctiveCost != null && correctiveCost > preventiveCost;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !costsReady) return;
    onRun({
      block: selected.name,
    });
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <form className="parameter-dialog" role="dialog" aria-modal="true" aria-labelledby="maintenance-dialog-title" onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}>
        <div className="parameter-dialog-header">
          <div><span className="panel-kicker">Política de manutenção</span><h2 id="maintenance-dialog-title">Custo ótimo</h2></div>
          <button type="button" aria-label="Fechar" onClick={onClose}>×</button>
        </div>
        <p className="muted">Selecione um bloco para comparar políticas pelo custo de longo prazo por hora. Reparo perfeito usa renovação; Kijima II usa WARA∞ (Weibull). A análise reutiliza os dados e custos salvos e independe da missão.</p>
        <div className="parameter-grid">
          <label><span>Bloco</span><select required value={block} onChange={(event) => setBlock(event.target.value)}><option value="">Selecione</option>{blocks.filter(supportsMaintenanceCost).map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label>
        </div>
        {selected && <p className={costsReady ? "muted" : "warning-message"}>
          {selected.repair_policy === "imperfect_kijima_ii" && <>Kijima II · q = {selected.repair_effectiveness_q} · mesmo efeito para PM e CM. </>}
          PMM / preventivo (Cp): {preventiveCost ?? "não informado"} · Corretivo (Cf): {correctiveCost ?? "não informado"}.
          {!costsReady && " Salve no bloco um PMM positivo, um custo corretivo maior e uma política compatível."}
        </p>}
        <div className="parameter-dialog-actions">
          <button type="button" onClick={onClose}>Cancelar</button>
          <button type="submit" className="primary-action" disabled={disabled || !costsReady}>Calcular custo</button>
        </div>
      </form>
    </div>
  );
}
