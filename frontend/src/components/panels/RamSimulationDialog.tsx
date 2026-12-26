import { useEffect, useState, type FormEvent } from "react";
import type { SimulationParams } from "../../api/analysis";

type Props = {
  open: boolean;
  defaultMission: number;
  disabled: boolean;
  onClose: () => void;
  onRun: (params: SimulationParams) => void;
};

export function RamSimulationDialog({ open, defaultMission, disabled, onClose, onRun }: Props) {
  const [mission, setMission] = useState(String(defaultMission));
  const [simulations, setSimulations] = useState("10000");
  const [points, setPoints] = useState("50");
  const [confidence, setConfidence] = useState("0.90");
  const [workers, setWorkers] = useState("-1");
  const [seed, setSeed] = useState("");

  useEffect(() => {
    if (open) setMission(String(defaultMission));
  }, [defaultMission, open]);

  if (!open) return null;

  function submit(event: FormEvent) {
    event.preventDefault();
    const params: SimulationParams = {
      T_missao: Number(mission),
      n_sim: Number(simulations),
      n_points: Number(points),
      confidence: Number(confidence),
      n_workers: Number(workers),
    };
    if (seed.trim()) params.seed = Number(seed);
    onRun(params);
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <form className="parameter-dialog" role="dialog" aria-modal="true" aria-labelledby="ram-dialog-title" onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}>
        <div className="parameter-dialog-header">
          <div>
            <span className="panel-kicker">Monte Carlo</span>
            <h2 id="ram-dialog-title">Simulação RAM</h2>
          </div>
          <button type="button" aria-label="Fechar" onClick={onClose}>×</button>
        </div>
        <p className="muted">As distribuições ajustadas dos blocos serão usadas automaticamente.</p>
        <div className="parameter-grid">
          <label><span>Horizonte de missão (h)</span><input type="number" min="0.001" step="any" required value={mission} onChange={(e) => setMission(e.target.value)} /></label>
          <label><span>Iterações MCS</span><input type="number" min="100" max="100000" step="100" required value={simulations} onChange={(e) => setSimulations(e.target.value)} /></label>
          <label><span>Pontos das curvas</span><input type="number" min="10" max="200" required value={points} onChange={(e) => setPoints(e.target.value)} /></label>
          <label><span>Nível de confiança</span><input type="number" min="0.01" max="0.99" step="0.01" required value={confidence} onChange={(e) => setConfidence(e.target.value)} /></label>
          <label><span>Workers (-1 = automático)</span><input type="number" min="-1" required value={workers} onChange={(e) => setWorkers(e.target.value)} /></label>
          <label><span>Seed (opcional)</span><input type="number" step="1" value={seed} onChange={(e) => setSeed(e.target.value)} /></label>
        </div>
        <div className="parameter-dialog-actions">
          <button type="button" onClick={onClose}>Cancelar</button>
          <button type="submit" className="primary-action" disabled={disabled}>Executar RAM</button>
        </div>
      </form>
    </div>
  );
}
