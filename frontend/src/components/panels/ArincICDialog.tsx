import { useEffect, useState, type FormEvent } from "react";
import type { ArincICParams } from "../../api/analysis";

type Props = {
  open: boolean;
  defaults: ArincICParams;
  disabled: boolean;
  onClose: () => void;
  onRun: (params: ArincICParams) => void;
};

export function ArincICDialog({ open, defaults, disabled, onClose, onRun }: Props) {
  const [time, setTime] = useState(String(defaults.t));
  const [target, setTarget] = useState(String(defaults.mtbf_target));
  const [threshold, setThreshold] = useState(String(defaults.f_max));

  useEffect(() => {
    if (!open) return;
    setTime(String(defaults.t));
    setTarget(String(defaults.mtbf_target));
    setThreshold(String(defaults.f_max));
  }, [open]);

  if (!open) return null;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = {
      t: Number(time),
      mtbf_target: Number(target),
      f_max: Number(threshold),
    };
    if (
      !Number.isFinite(params.t) || params.t <= 0 ||
      !Number.isFinite(params.mtbf_target) || params.mtbf_target <= 0 ||
      !Number.isFinite(params.f_max) || params.f_max <= 0 || params.f_max >= 1
    ) return;
    onRun(params);
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <form className="parameter-dialog" role="dialog" aria-modal="true" aria-labelledby="arinc-dialog-title" onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}>
        <div className="parameter-dialog-header">
          <div>
            <span className="panel-kicker">Alocação de confiabilidade</span>
            <h2 id="arinc-dialog-title">ARINC-IC</h2>
          </div>
          <button type="button" aria-label="Fechar" onClick={onClose}>×</button>
        </div>
        <p className="muted">Distribui a meta de MTBF entre os blocos segundo criticidade e viabilidade de melhoria.</p>
        <div className="parameter-grid">
          <label><span>Tempo de análise (h)</span><input type="number" min="0.001" step="any" required value={time} onChange={(event) => setTime(event.target.value)} /></label>
          <label><span>MTBF alvo do sistema (h)</span><input type="number" min="0.001" step="any" required value={target} onChange={(event) => setTarget(event.target.value)} /></label>
          <label><span>Limiar de feasibility</span><input type="number" min="0.001" max="0.999999" step="any" required value={threshold} onChange={(event) => setThreshold(event.target.value)} /></label>
        </div>
        <div className="parameter-dialog-actions">
          <button type="button" onClick={onClose}>Cancelar</button>
          <button type="submit" className="primary-action" disabled={disabled}>Executar ARINC-IC</button>
        </div>
      </form>
    </div>
  );
}
