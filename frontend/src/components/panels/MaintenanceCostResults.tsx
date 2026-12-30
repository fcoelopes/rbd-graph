import type { MaintenanceCostResponse } from "../../api/analysis";

const number = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
const rate = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 4 });

export function MaintenanceCostResults({ result }: { result: MaintenanceCostResponse }) {
  const points = result.curve.filter((point) => point.interval > 0 && point.cost_rate > 0 && Number.isFinite(point.cost_rate));
  const width = 320;
  const height = 190;
  const left = 48;
  const right = 12;
  const top = 12;
  const bottom = 32;
  const xMin = 0;
  const xMax = result.max_interval;
  const yMin = Math.min(...points.map((point) => point.cost_rate), result.minimum_cost_rate);
  const yMax = Math.max(...points.map((point) => point.cost_rate), result.minimum_cost_rate);
  const logMin = Math.log10(yMin);
  const logRange = Math.max(0.001, Math.log10(yMax) - logMin);
  const x = (value: number) => left + (value - xMin) / xMax * (width - left - right);
  const y = (value: number) => top + (1 - (Math.log10(value) - logMin) / logRange) * (height - top - bottom);
  const path = points.map((point, index) => `${index === 0 ? "M" : "L"} ${x(point.interval).toFixed(2)} ${y(point.cost_rate).toFixed(2)}`).join(" ");
  const optimumX = x(result.optimal_interval);
  const optimumY = y(result.minimum_cost_rate);

  return (
    <section className="panel-section results-panel maintenance-results">
      <div className="results-header"><div><span className="panel-kicker">Custo de manutenção</span><h3>{result.block}</h3></div></div>
      <div className="maintenance-kpi"><span>Melhor intervalo no horizonte</span><strong>{number.format(result.optimal_interval)} h</strong><small>Custo esperado: {rate.format(result.minimum_cost_rate)} / h</small></div>
      {result.at_horizon_limit && <p className="warning-message">O melhor ponto está no limite do horizonte. Amplie a busca antes de definir a política.</p>}
      <div className="maintenance-chart">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Curva de custo esperado por hora. Melhor intervalo: ${number.format(result.optimal_interval)} horas.`}>
          <line x1={left} y1={top} x2={left} y2={height-bottom} stroke="#7184a8" />
          <line x1={left} y1={height-bottom} x2={width-right} y2={height-bottom} stroke="#7184a8" />
          <path d={path} fill="none" stroke="#7b94ff" strokeWidth="2.5" />
          <line x1={optimumX} y1={top} x2={optimumX} y2={height-bottom} stroke="#eeb567" strokeDasharray="4 3" />
          <circle cx={optimumX} cy={optimumY} r="5" fill="#eeb567" />
          <text x={left} y={height-8} fill="#a8b8d9" fontSize="10">0</text>
          <text x={width-right} y={height-8} textAnchor="end" fill="#a8b8d9" fontSize="10">{number.format(xMax)} h</text>
          <text x={left-5} y={top+5} textAnchor="end" fill="#a8b8d9" fontSize="9">{rate.format(yMax)}</text>
          <text x={left-5} y={height-bottom} textAnchor="end" fill="#a8b8d9" fontSize="9">{rate.format(yMin)}</text>
        </svg>
        <small>Eixo vertical em escala logarítmica · custo por hora</small>
      </div>
      <dl className="maintenance-details"><div><dt>PMM / preventivo (Cp)</dt><dd>{number.format(result.preventive_cost)}</dd></div><div><dt>Corretivo (Cf)</dt><dd>{number.format(result.corrective_cost)}</dd></div><div><dt>Modelo</dt><dd>{result.distribution}</dd></div></dl>
      <p className="muted">{result.method_note}</p>
      <p className="muted">Ao gerar o PDF agora, este gráfico e estes parâmetros serão incluídos no relatório.</p>
    </section>
  );
}
