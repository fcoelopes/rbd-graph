type CanvasToolbarProps = {
  onSave: () => void;
  onCalc: () => void;
  onSummary: () => void;
  isBusy: boolean;
};

export function CanvasToolbar({ onSave, onCalc, onSummary, isBusy }: CanvasToolbarProps) {
  return (
    <div className="canvas-toolbar">
      <button type="button" className="primary-action" onClick={onSave} disabled={isBusy}>
        Salvar
      </button>
      <button type="button" onClick={onCalc} disabled={isBusy}>
        Calcular
      </button>
      <button type="button" onClick={onSummary} disabled={isBusy}>
        Summary
      </button>
      <button type="button" disabled>
        Simular RAM
      </button>
      <button type="button" disabled>
        ARINC-IC
      </button>
      <button type="button" disabled>
        Relatorio PDF
      </button>
    </div>
  );
}
