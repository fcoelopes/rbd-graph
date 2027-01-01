import type { MaintenanceCostResponse } from "../../api/analysis";
import "./maintenance-cost.css";

const number = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 3 });
const rate = new Intl.NumberFormat("pt-BR", { maximumSignificantDigits: 8 });

export function MaintenanceCostResults({ result }: { result: MaintenanceCostResponse }) {
  const wara = result.method === "wara_infinity";
  const staticOptimum = wara ? result.static_interval : result.optimal_interval;
  const points = result.curve.filter((point) => point.interval > 0 && point.cost_rate > 0 && Number.isFinite(point.cost_rate));
  const width = 320;
  const height = 190;
  const left = 60;
  const right = 12;
  const top = 12;
  const bottom = 32;
  const xMin = 0;
  const xMax = result.max_interval;
  const yMin = Math.min(...points.map((point) => point.cost_rate), result.minimum_cost_rate);
  const yMax = Math.max(...points.map((point) => point.cost_rate), result.run_to_failure_rate);
  const logMin = Math.log10(yMin);
  const logRange = Math.max(0.001, Math.log10(yMax) - logMin);
  const x = (value: number) => left + (value - xMin) / xMax * (width - left - right);
  const y = (value: number) => top + (1 - (Math.log10(value) - logMin) / logRange) * (height - top - bottom);
  const path = points.map((point, index) => `${index === 0 ? "M" : "L"} ${x(point.interval).toFixed(2)} ${y(point.cost_rate).toFixed(2)}`).join(" ");
  const optimumX = staticOptimum == null ? null : x(staticOptimum);
  const recommendation = result.recommended_strategy === "failure_limit" && result.optimal_virtual_age != null
    ? number.format(result.optimal_virtual_age) + " h de idade virtual"
    : result.optimal_interval == null ? "Operar até a falha" : number.format(result.optimal_interval) + " h";
  const strategyLabel = result.recommended_strategy === "failure_limit" ? "Limite de falha"
    : result.policy === "run_to_failure" ? "Política de menor custo"
    : wara ? "Intervalo estático recomendado" : "Intervalo ótimo de troca preventiva";
  const axis = new Intl.NumberFormat("pt-BR",{maximumSignificantDigits:3,notation:yMin<.001?"scientific":"standard"});
  const optimumY = y(wara ? result.static_cost_rate ?? result.minimum_cost_rate : result.minimum_cost_rate);

  return (
    <section className="panel-section results-panel maintenance-results">
      <div className="results-header"><div><span className="panel-kicker">Custo de manutenção</span><h3>{result.block}</h3></div></div>
      <div className="maintenance-kpi">
        <span>{strategyLabel}</span>
        <strong>{recommendation}</strong>
        <small>Custo de longo prazo · {rate.format(result.minimum_cost_rate)} / h</small>
      </div>
      <dl className="maintenance-details">
        <div><dt>Operar até a falha</dt><dd>{rate.format(result.run_to_failure_rate)} / h</dd></div>
        <div><dt>Economia estimada</dt><dd>{number.format(result.savings_percent)}%</dd></div>
        <div><dt>{wara ? "Intervalo médio entre falhas (sem PM)" : "Vida média"}</dt><dd>{number.format(result.mttf)} h</dd></div>
      </dl>
      {wara && <dl className="maintenance-details">
        <div><dt>Política estática</dt><dd><span>{result.static_interval == null ? "Sem PM" : number.format(result.static_interval) + " h"}</span><span>{rate.format(result.static_cost_rate ?? result.run_to_failure_rate)} / h</span></dd></div>
        <div><dt>Limite de idade virtual</dt><dd><span>{result.failure_limit_age == null ? "Sem PM" : number.format(result.failure_limit_age) + " h"}</span><span>{rate.format(result.failure_limit_cost_rate ?? result.run_to_failure_rate)} / h</span></dd></div>
      </dl>}
      <div className="maintenance-chart">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Curva de custo esperado por hora. Recomendação: ${recommendation}.`}>
          <line x1={left} y1={top} x2={left} y2={height-bottom} stroke="#7184a8" />
          <line x1={left} y1={height-bottom} x2={width-right} y2={height-bottom} stroke="#7184a8" />
          <path d={path} fill="none" stroke="#7b94ff" strokeWidth="2.5" />
          <line x1={left} y1={y(result.run_to_failure_rate)} x2={width-right} y2={y(result.run_to_failure_rate)} stroke="#0f766e" strokeDasharray="5 3" />
          {optimumX!==null && <>
          <line x1={optimumX} y1={top} x2={optimumX} y2={height-bottom} stroke="#eeb567" strokeDasharray="4 3" />
          <circle cx={optimumX} cy={optimumY} r="5" fill="#eeb567" />
          </>}
          <text x={left} y={height-8} className="maintenance-axis-label" fontSize="10">0</text>
          <text x={width-right} y={height-8} textAnchor="end" className="maintenance-axis-label" fontSize="10">{number.format(xMax)} h</text>
          <text x={left-5} y={top+5} textAnchor="end" className="maintenance-axis-label" fontSize="9">{axis.format(yMax)}</text>
          <text x={left-5} y={height-bottom} textAnchor="end" className="maintenance-axis-label" fontSize="9">{axis.format(yMin)}</text>
        </svg>
        <small>{wara ? "Curva da política estática; marcador = melhor intervalo estático. " : ""}Custo por hora em escala logarítmica. Linha verde tracejada · operar até a falha.</small>
      </div>
      <dl className="maintenance-details"><div><dt>PMM / preventivo (Cp)</dt><dd>{number.format(result.preventive_cost)}</dd></div><div><dt>Corretivo (Cf)</dt><dd>{number.format(result.corrective_cost)}</dd></div><div className="maintenance-model"><dt>Modelo</dt><dd>{result.distribution}</dd></div></dl>
      <p className="muted">{result.method_note}</p>
      <p className="muted">Ao gerar o PDF agora, este gráfico e estes parâmetros serão incluídos no relatório.</p>
    </section>
  );
}
