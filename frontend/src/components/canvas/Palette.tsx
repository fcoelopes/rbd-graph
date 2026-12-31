import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Gate } from "../../types/api";
import { Box, GitMerge, Layers3, PanelLeftClose, PanelLeftOpen } from "lucide-react";

export type PaletteItemKind = "composition" | "block" | Gate["type"];

const items: Array<{ id: PaletteItemKind; label: string; hint: string }> = [
  { id: "composition", label: "União", hint: "Compor sistemas" },
  { id: "block", label: "Bloco", hint: "Componente físico" },
  { id: "series", label: "Gate série", hint: "Falha encadeada" },
];

type PaletteProps = {
  direct?: boolean;
  onCreate: (kind: PaletteItemKind) => void;
  disabled?: boolean;
  analysisActions: ReactNode;
  collapsed: boolean;
  onToggle: () => void;
};

export function Palette({ direct, onCreate, disabled = false, analysisActions, collapsed, onToggle }: PaletteProps) {
  return (
    <aside className="palette" id="studio-analysis-panel" aria-label="Ferramentas do RBD">
      <div className="palette-toggle-row">
        <button type="button" className="palette-toggle" onClick={onToggle}
          aria-label={collapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
          title={collapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
          aria-expanded={!collapsed}>
          {collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
        </button>
      </div>
      <div className="palette-heading">
        <p className="eyebrow">Construção</p>
        <h2>Componentes</h2>
      </div>
      <div className="palette-list">
        {items.filter((item) => !direct || item.id === "block").map(({ id, label, hint }) => (
          <PaletteEntry
            key={id}
            label={label}
            hint={hint}
            icon={paletteIcon(id)}
            iconClass={`palette-icon-${id}`}
            aria-label={collapsed ? label : undefined}
            title={collapsed ? label : undefined}
            onClick={() => onCreate(id)}
            draggable={!disabled}
            onDragStart={(event) => {
              event.dataTransfer.setData("application/rbd-palette", id);
              event.dataTransfer.effectAllowed = "copy";
            }}
            disabled={disabled}
          />
        ))}
      </div>
      <div className="palette-analysis">
        <div className="palette-heading"><p className="eyebrow">Resultados</p><h2>Análises</h2></div>
        {analysisActions}
      </div>
    </aside>
  );
}

type PaletteEntryProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  label: string;
  hint: string;
  icon: ReactNode;
  iconClass?: string;
};

export function PaletteEntry({ label, hint, icon, iconClass = "", ...buttonProps }: PaletteEntryProps) {
  return (
    <button type="button" {...buttonProps} className="palette-item">
      <span className={`palette-icon ${iconClass}`}>{icon}</span>
      <span className="palette-item-copy"><strong>{label}</strong><small>{hint}</small></span>
      <span className="palette-item-add" aria-hidden="true">+</span>
    </button>
  );
}

function paletteIcon(id: PaletteItemKind) {
  if (id === "composition") return <Layers3 size={18} />;
  if (id === "block") return <Box size={18} />;
  if (id === "series") return <GitMerge size={18} />;
  return <GitMerge size={18} />;
}
