import { Activity, BarChart3, FileDown, Grid2X2, Target, Wrench } from "lucide-react";
import { PaletteEntry } from "./Palette";

type CanvasToolbarProps = {
  onBco: () => void;
  onSummary: () => void;
  onSimulate: () => void;
  onArincIC: () => void;
  onMaintenanceCost: () => void;
  onReport: () => void;
  isBusy: boolean;
  collapsed: boolean;
  reportIncludesRam: boolean;
  reportIncludesArinc: boolean;
};

export function CanvasToolbar({
  onBco,
  onSummary,
  onSimulate,
  onArincIC,
  onMaintenanceCost,
  onReport,
  isBusy,
  collapsed,
  reportIncludesRam,
  reportIncludesArinc,
}: CanvasToolbarProps) {
  const reportLabel = reportIncludesRam && reportIncludesArinc ? "PDF RAM + ARINC" : reportIncludesRam ? "PDF com RAM" : reportIncludesArinc ? "PDF com ARINC" : "Relatório PDF";
  const actions = [
    { label: "Resumo", hint: "Visão geral", icon: <BarChart3 size={18} />, onClick: onSummary },
    { label: "Simular RAM", hint: "Disponibilidade", icon: <Activity size={18} />, onClick: onSimulate },
    { label: "Otimizar BCO", hint: "Alocação ótima", icon: <Target size={18} />, onClick: onBco },
    { label: "ARINC-IC", hint: "Metas por ativo", icon: <Grid2X2 size={18} />, onClick: onArincIC },
    { label: "Custo ótimo", hint: "Manutenção", icon: <Wrench size={18} />, onClick: onMaintenanceCost },
    { label: reportLabel, hint: "Exportar análise", icon: <FileDown size={18} />, onClick: onReport },
  ];

  return (
    <div className="palette-list palette-analysis-list" role="toolbar" aria-label="Análises">
      {actions.map(({ label, hint, icon, onClick }) => (
        <PaletteEntry
          key={label}
          label={label}
          hint={hint}
          icon={icon}
          onClick={onClick}
          disabled={isBusy}
          title={collapsed ? label : undefined}
          aria-label={collapsed ? label : undefined}
        />
      ))}
    </div>
  );
}
