type CanvasToolbarProps = {
  onSave: () => void;
  onCalc: () => void;
  onSummary: () => void;
  onSimulate: () => void;
  onReport: () => void;
  analysisTime: string;
  onAnalysisTimeChange: (value: string) => void;
  isBusy: boolean;
  reportIncludesRam: boolean;
};

export function CanvasToolbar({
  onSave,
  onCalc,
  onSummary,
  onSimulate,
  onReport,
  analysisTime,
  onAnalysisTimeChange,
  isBusy,
  reportIncludesRam,
}: CanvasToolbarProps) {
  return (
    <div className="canvas-toolbar">
      <label className="toolbar-time-control">
        <span>Tempo do cálculo (h)</span>
        <input
          type="number"
          min="0.001"
          step="any"
          value={analysisTime}
          onChange={(event) => onAnalysisTimeChange(event.target.value)}
          disabled={isBusy}
        />
      </label>
      <button type="button" className="primary-action" onClick={onSave} disabled={isBusy}>
        Salvar
      </button>
      <button type="button" onClick={onCalc} disabled={isBusy}>
        Calcular
      </button>
      <button type="button" onClick={onSummary} disabled={isBusy}>
        Summary
      </button>
      <button type="button" onClick={onSimulate} disabled={isBusy}>
        Simular RAM
      </button>
      <button type="button" disabled>
        ARINC-IC
      </button>
      <button type="button" onClick={onReport} disabled={isBusy}>
        {reportIncludesRam ? "PDF com RAM" : "Relatorio PDF"}
      </button>
    </div>
  );
}
