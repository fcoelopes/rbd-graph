import type { Block } from "../../types/api";

export function BlockProperties({ block }: { block: Block }) {
  return (
    <section className="panel-section">
      <h3>{block.name}</h3>
      <dl className="property-list">
        <dt>Modelo</dt>
        <dd>{block.model_type}</dd>
        <dt>Falha</dt>
        <dd>{block.failure_process || "-"}</dd>
        <dt>Reparo</dt>
        <dd>{block.repair_process || "-"}</dd>
        <dt>TTFs</dt>
        <dd>{block.ttf.length}</dd>
        <dt>Repair times</dt>
        <dd>{block.repair_times.length}</dd>
        <dt>Feasibility</dt>
        <dd>{block.feasibility.toFixed(2)}</dd>
      </dl>
    </section>
  );
}
