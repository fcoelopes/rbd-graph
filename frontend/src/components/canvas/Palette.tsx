import type { Gate } from "../../types/api";

export type PaletteItemKind = "composition" | "block" | Gate["type"];

const items: Array<{ id: PaletteItemKind; label: string; hint: string }> = [
  { id: "composition", label: "União", hint: "Compor sistemas" },
  { id: "block", label: "Bloco", hint: "Componente fisico" },
  { id: "series", label: "Gate serie", hint: "Falha encadeada" },
  { id: "parallel", label: "Gate paralelo", hint: "Redundancia" },
  { id: "koon", label: "Gate k/n", hint: "Votacao" },
];

type PaletteProps = {
  onCreate: (kind: PaletteItemKind) => void;
  disabled?: boolean;
};

export function Palette({ onCreate, disabled = false }: PaletteProps) {
  return (
    <aside className="palette" aria-label="Paleta RBD">
      <div>
        <p className="eyebrow">RBD</p>
        <h2>Paleta</h2>
      </div>
      <div className="palette-list">
        {items.map(({ id, label, hint }) => (
          <button
            key={id}
            type="button"
            className="palette-item"
            onClick={() => onCreate(id)}
            draggable={!disabled}
            onDragStart={(event) => {
              event.dataTransfer.setData("application/rbd-palette", id);
              event.dataTransfer.effectAllowed = "copy";
            }}
            disabled={disabled}
          >
            <span className="palette-icon">{paletteIcon(id)}</span>
            <span>
              <strong>{label}</strong>
              <small>{hint}</small>
            </span>
          </button>
        ))}
      </div>
      <p className="muted small">Clique para criar no canvas. Arraste os conectores para montar a topologia.</p>
    </aside>
  );
}

function paletteIcon(id: PaletteItemKind) {
  if (id === "composition") return "U";
  if (id === "block") return "B";
  return "G";
}
