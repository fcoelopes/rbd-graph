import { Activity, BarChart3, Clock3, FileDown, TrendingUp, Wrench } from "lucide-react";

type CanvasToolbarProps = {
  onBco: () => void;
  onSummary: () => void;
  onRga: () => void;
  onSimulate: () => void;
  onArincIC: () => void;
  onMaintenanceCost: () => void;
  onReport: () => void;
  analysisTime: string;
  onAnalysisTimeChange: (value: string) => void;
  isBusy: boolean;
  reportIncludesRam: boolean;
  reportIncludesArinc: boolean;
};

export function CanvasToolbar({
  onBco,
  onSummary,
  onRga,
  onSimulate,
  onArincIC,
  onMaintenanceCost,
  onReport,
  analysisTime,
  onAnalysisTimeChange,
  isBusy,
  reportIncludesRam,
  reportIncludesArinc,
}: CanvasToolbarProps) {
  return (
    <div className="canvas-toolbar" role="toolbar" aria-label="Ferramentas do RBD">
      <label className="toolbar-time-control">
        <span><Clock3 size={14} /> Tempo de análise <em>(h)</em></span>
        <input
          type="number"
          min="0.001"
          step="any"
          value={analysisTime}
          onChange={(event) => onAnalysisTimeChange(event.target.value)}
          disabled={isBusy}
          placeholder="Ex.: 8760"
        />
      </label>
      <div className="toolbar-actions" aria-label="Ações do sistema">
        <div className="toolbar-action-group" role="group" aria-label="Análise">
          <button type="button" onClick={onSummary} disabled={isBusy} title="Ver resumo"><BarChart3 size={16} /> Resumo</button>
          <button type="button" onClick={onRga} disabled={isBusy} title="Crescimento da confiabilidade"><TrendingUp size={16} /> RGA</button>
          <button type="button" onClick={onSimulate} disabled={isBusy} title="Simular disponibilidade RAM"><Activity size={16} /> Simular RAM</button>
          <button type="button" onClick={onBco} disabled={isBusy}>Otimizar BCO</button>
          <button type="button" onClick={onArincIC} disabled={isBusy} title="Alocar metas ARINC-IC">ARINC-IC</button>
          <button type="button" onClick={onMaintenanceCost} disabled={isBusy} title="Calcular custo ótimo de manutenção por bloco"><Wrench size={16} /> Custo ótimo</button>
        </div>
        <button type="button" className="toolbar-report" onClick={onReport} disabled={isBusy} title="Gerar relatório PDF"><FileDown size={16} /> {reportIncludesRam && reportIncludesArinc ? "PDF RAM + ARINC" : reportIncludesRam ? "PDF com RAM" : reportIncludesArinc ? "PDF com ARINC" : "Relatório PDF"}</button>
      </div>
    </div>
  );
}
