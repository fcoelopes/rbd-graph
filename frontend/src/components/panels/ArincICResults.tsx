import type { ArincICBlock, ArincICResponse } from "../../api/analysis";

export function ArincICResults({ result }: { result: ArincICResponse }) {
  return (
    <section className="panel-section results-panel arinc-panel">
      <div className="results-header">
        <div><span className="panel-kicker">Alocação ARINC-IC</span><h3>{result.system}</h3></div>
        <span className="time-pill">t = {formatHours(result.t)}</span>
      </div>

      <div className="arinc-summary">
        <div><span>MTBF alvo do sistema</span><strong>{formatHours(result.mtbf_system_req)}</strong></div>
        <div><span>R atual do sistema</span><strong>{formatPercent(result.R_system)}</strong></div>
        <div><span>R meta do sistema</span><strong>{formatPercent(Math.exp(-result.t / result.mtbf_system_req))}</strong></div>
        <div><span>R após alocação</span><strong>{formatPercent(result.R_system_allocated)}</strong></div>
        <div><span>Blocos elegíveis</span><strong>{result.blocks_active.length}</strong></div>
        <div><span>Limite feasibility</span><strong>{formatDecimal(result.feasibility_threshold, 2)}</strong></div>
      </div>

      <div className="arinc-section-heading"><strong>Metas por bloco</strong><span>{result.blocks_active.length}</span></div>
      {result.blocks_active.length ? result.blocks_active.map((block, index) => (
        <ArincBlockCard key={block.name} block={block} rank={index + 1} />
      )) : <p className="warning-message">Nenhum bloco elegível neste limiar. Aumente o limite de feasibility para calcular metas.</p>}

      {result.blocks_excluded.length > 0 && (
        <>
          <div className="arinc-section-heading"><strong>Fora da alocação</strong><span>{result.blocks_excluded.length}</span></div>
          {result.blocks_excluded.map((block) => (
            <div className="arinc-excluded" key={block.name}>
              <strong>{block.name}</strong>
              <span>Feasibility {formatDecimal(block.feasibility, 2)} acima do limite</span>
            </div>
          ))}
        </>
      )}

      <details className="arinc-method">
        <summary>Como a alocação foi calculada</summary>
        <p>{result.method_note}</p>
      </details>
    </section>
  );
}

function ArincBlockCard({ block, rank }: { block: ArincICBlock; rank: number }) {
  const gapTone = block.mtbf_gap !== null && block.mtbf_gap > 0 ? "needs-work" : "on-target";
  return (
    <article className="arinc-block-card">
      <div className="arinc-block-heading">
        <span className="arinc-rank">{String(rank).padStart(2, "0")}</span>
        <strong>{block.name}</strong>
        {block.capex_signal && <span className="arinc-capex">CAPEX</span>}
      </div>
      <div className="arinc-block-metrics">
        <div><span>MTBF atual</span><strong>{formatHours(block.mtbf_current)}</strong></div>
        <div><span>Meta</span><strong>{formatHours(block.mtbf_target)}</strong></div>
        <div className={gapTone}><span>Gap</span><strong>{formatSignedHours(block.mtbf_gap)}</strong></div>
      </div>
      <div className="arinc-block-secondary">
        <span>CI {formatDecimal(block.ic, 3)}</span>
        <span>Peso {formatPercent(block.weight)}</span>
        <span>Feas. {formatDecimal(block.feasibility, 2)}</span>
      </div>
      <div className="arinc-reliability"><span>R(t) atual {formatPercent(block.R_current)}</span><span>Meta {formatPercent(block.R_target)}</span></div>
      <details className="arinc-interpretation">
        <summary>Interpretação</summary>
        <p>{block.pm_interpretation}</p>
        <p>{block.project_interpretation}</p>
      </details>
    </article>
  );
}

function formatHours(value: number | null) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h`
    : "—";
}

function formatSignedHours(value: number | null) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return `${value > 0 ? "+" : ""}${formatHours(value)}`;
}

function formatPercent(value: number | null) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`
    : "—";
}

function formatDecimal(value: number | null, digits: number) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })
    : "—";
}
