const items = [
  ["block", "Bloco"],
  ["series", "Gate serie"],
  ["parallel", "Gate paralelo"],
  ["koon", "Gate k/n"],
];

export function Palette() {
  return (
    <aside className="palette" aria-label="Paleta RBD">
      <div>
        <p className="eyebrow">RBD</p>
        <h2>Paleta</h2>
      </div>
      <div className="palette-list">
        {items.map(([id, label]) => (
          <button key={id} type="button" className="palette-item" disabled>
            <span className="palette-icon">{id === "block" ? "B" : "G"}</span>
            {label}
          </button>
        ))}
      </div>
      <p className="muted small">Criacao drag-and-drop entra na proxima fatia.</p>
    </aside>
  );
}
