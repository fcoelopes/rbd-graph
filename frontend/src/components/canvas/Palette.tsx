import type { Gate } from "../../types/api";
import { Box, GitBranch, GitMerge, Grid2X2, Info, Layers3 } from "lucide-react";

export type PaletteItemKind = "composition" | "block" | Gate["type"];

const items: Array<{ id: PaletteItemKind; label: string; hint: string }> = [
  { id: "composition", label: "União", hint: "Compor sistemas" },
  { id: "block", label: "Bloco", hint: "Componente físico" },
  { id: "series", label: "Gate série", hint: "Falha encadeada" },
  { id: "parallel", label: "Gate paralelo", hint: "Redundância" },
  { id: "koon", label: "Gate k/n", hint: "Votação" },
];

type PaletteProps = {
  direct?: boolean;
  onCreate: (kind: PaletteItemKind) => void;
  onToggle: () => void;
  collapsed: boolean;
  disabled?: boolean;
};

export function Palette({ direct, onCreate, onToggle, collapsed, disabled = false }: PaletteProps) {
  return (
    <aside className="palette" aria-label="Paleta RBD">
      <div className="palette-brand">
        <button
          type="button"
          className="palette-brand-button"
          onClick={onToggle}
          aria-label={collapsed ? "Expandir menu de componentes" : "Recolher menu de componentes"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expandir menu" : "Recolher menu"}
        >
          <span className="palette-brand-mark"><Grid2X2 size={19} strokeWidth={2.2} aria-hidden="true" /></span>
          <span className="palette-brand-copy"><strong>RBD Studio</strong><small>Editor de confiabilidade</small></span>
        </button>
      </div>
      <div className="palette-heading">
        <p className="eyebrow">Construção</p>
        <h2>Componentes</h2>
        <p>Adicione elementos ao diagrama</p>
      </div>
      <div className="palette-list">
        {items.filter(item=>!direct || (item.id!=="composition" && item.id!=="series")).map(({ id, label, hint }) => (
          <button
            key={id}
            type="button"
            className="palette-item"
            aria-label={collapsed ? `${label}: ${hint}` : undefined}
            title={collapsed ? `${label} · ${hint}` : undefined}
            onClick={() => onCreate(id)}
            draggable={!disabled}
            onDragStart={(event) => {
              event.dataTransfer.setData("application/rbd-palette", id);
              event.dataTransfer.effectAllowed = "copy";
            }}
            disabled={disabled}
          >
            <span className={`palette-icon palette-icon-${id}`}>{paletteIcon(id)}</span>
            <span className="palette-item-copy"><strong>{label}</strong><small>{hint}</small></span>
            <span className="palette-item-add" aria-hidden="true">+</span>
          </button>
        ))}
      </div>
      <div className="palette-tip"><Info size={16} /><p>Clique para adicionar ou arraste para o canvas. Depois, conecte os elementos.</p></div>
    </aside>
  );
}

function paletteIcon(id: PaletteItemKind) {
  if (id === "composition") return <Layers3 size={18} />;
  if (id === "block") return <Box size={18} />;
  if (id === "series") return <GitMerge size={18} />;
  if (id === "parallel") return <GitBranch size={18} />;
  return <Grid2X2 size={18} />;
}
