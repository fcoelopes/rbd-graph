import type { Gate } from "../../types/api";

export function GateProperties({ gate }: { gate: Gate }) {
  return (
    <section className="panel-section">
      <h3>{gate.name}</h3>
      <dl className="property-list">
        <dt>Tipo</dt>
        <dd>{gate.type}</dd>
        <dt>k</dt>
        <dd>{gate.k}</dd>
      </dl>
    </section>
  );
}
