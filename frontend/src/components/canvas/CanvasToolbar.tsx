import { Activity, BarChart3, Calculator, Clock3, FileDown, Save, Wrench } from "lucide-react";

type CanvasToolbarProps = {
  onSave: () => void;
  onCalc: () => void;
  onSummary: () => void;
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
  onSave,
  onCalc,
  onSummary,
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
          <button type="button" onClick={onCalc} disabled={isBusy} title="Calcular confiabilidade"><Calculator size={16} /> Calcular</button>
          <button type="button" onClick={onSummary} disabled={isBusy} title="Ver resumo"><BarChart3 size={16} /> Resumo</button>
          <button type="button" onClick={onSimulate} disabled={isBusy} title="Simular disponibilidade RAM"><Activity size={16} /> Simular RAM</button>
          <button type="button" onClick={onArincIC} disabled={isBusy} title="Alocar metas ARINC-IC">ARINC-IC</button>
          <button type="button" onClick={onMaintenanceCost} disabled={isBusy} title="Calcular custo ótimo de substituição preventiva"><Wrench size={16} /> Custo ótimo</button>
        </div>
        <button type="button" className="toolbar-report" onClick={onReport} disabled={isBusy} title="Gerar relatório PDF"><FileDown size={16} /> {reportIncludesRam && reportIncludesArinc ? "PDF RAM + ARINC" : reportIncludesRam ? "PDF com RAM" : reportIncludesArinc ? "PDF com ARINC" : "Relatório PDF"}</button>
        <button type="button" className="primary-action toolbar-save" onClick={onSave} disabled={isBusy} title="Salvar sistema"><Save size={16} /> Salvar</button>
      </div>
    </div>
  );
}
