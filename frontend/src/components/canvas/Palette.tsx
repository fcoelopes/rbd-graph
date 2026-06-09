const items = [
  ["block", "Bloco", "Componente fisico"],
  ["series", "Gate serie", "Falha encadeada"],
  ["parallel", "Gate paralelo", "Redundancia"],
  ["koon", "Gate k/n", "Votacao"],
];

export function Palette() {
  return (
    <aside className="palette" aria-label="Paleta RBD">
      <div>
        <p className="eyebrow">RBD</p>
        <h2>Paleta</h2>
      </div>
      <div className="palette-list">
        {items.map(([id, label, hint]) => (
          <button key={id} type="button" className="palette-item" disabled>
            <span className="palette-icon">{id === "block" ? "B" : "G"}</span>
            <span>
              <strong>{label}</strong>
              <small>{hint}</small>
            </span>
          </button>
        ))}
      </div>
      <p className="muted small">Criacao drag-and-drop entra na proxima fatia.</p>
    </aside>
  );
}
