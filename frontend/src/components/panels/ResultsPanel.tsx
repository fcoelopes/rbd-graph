import {GrowthSample} from "./GrowthSample";
import {GrowthPanel,growthTitles} from "./GrowthPanel";
import {ConfidenceControls} from "./ConfidenceControls";
import { useEffect, useMemo, useState } from "react";
import { useResultsStore } from "../../store/results";
import type { ArincICResponse } from "../../api/analysis";
import { ArincICResults } from "./ArincICResults";
import { MaintenanceCostResults } from "./MaintenanceCostResults";
import type { MaintenanceCostResponse } from "../../api/analysis";
import type { Block } from "../../types/api";

type Tone = "good" | "warn" | "bad" | "muted";

export type ComponentMetric = {
  crow?: {age:number|null; beta:number|null; trend:string; mtbf:number|null; mttr:number|null};
  name: string;
  modelType: string;
  process: string;
  value: number;
  label: string;
  detail: string;
  ib: number | null;
  ci: number | null;
};

type FitAlternative = {
  distType: string;
  aicc: number | null;
  ad: number | null;
  adWarn: boolean;
  selected: boolean;
};

type LifePoint = { time: number; reliability: number; hazard: number | null };

type FitModel = {
  adRejected?: boolean;
  name: string;
  lifeCurve: LifePoint[];
  ci: Record<string,unknown>;
  repairable: boolean;
  modelType: string;
  distribution: string;
  distributionType: string;
  parameters: Array<{ label: string; value: string }>;
  settings: string[];
  summary: Array<{ label: string; value: string }>;
  alternatives: FitAlternative[];
  warning: string | null;
};

type ResultsPanelProps = {
  blocks?: Block[];
  system: string;
};

type ResultsTab = "overview" | "structure" | "components" | "life";

type RamAvailabilityCurve = {
  times: number[];
  mean: number[];
  low: number[];
  high: number[];
};

export function ResultsPanel({ blocks = [], system }: ResultsPanelProps) {
  const { lastType, lastSystem, lastResult, basis, setBasis } = useResultsStore();
  const belongsToCurrentSystem = lastSystem === system;
  const visibleResult = belongsToCurrentSystem ? lastResult : null;
  const result = asRecord(visibleResult);
  const blockByName = useMemo(() => new Map(blocks.map((block) => [block.name, block])), [blocks]);
  const fitModels = useMemo(() => fittingModels(result, blockByName), [visibleResult, blockByName]);
  const [selectedFitName, setSelectedFitName] = useState("");
  const [bandsVisible,setBandsVisible] = useState(true);
  const [activeTab, setActiveTab] = useState<ResultsTab>("overview");
  const selectedFit = fitModels.find((fit) => fit.name === selectedFitName) ?? fitModels[0] ?? null;
  const summaryRoot = asRecord(result.root);
  const hasSummary = Object.keys(summaryRoot).length > 0;
  const isRamResult = lastType === "simulate" || numberValue(result.A_mean) !== null;
  const availabilityCurve = ramAvailabilityCurve(result);

  useEffect(() => {
    if (!fitModels.length) {
      setSelectedFitName("");
      return;
    }
    if (!fitModels.some((fit) => fit.name === selectedFitName)) {
      setSelectedFitName(fitModels[0].name);
    }
  }, [fitModels, selectedFitName]);

  useEffect(() => {
    setActiveTab(lastType === "summary" ? "structure" : "overview");
  }, [lastSystem, lastType, belongsToCurrentSystem]);

  if (!visibleResult) {
    return (
      <section className="panel-section">
        <h3>Resultado</h3>
        <p className="muted">Execute uma analise para ver os dados aqui.</p>
      </section>
    );
  }

  if (lastType === "maintenance-cost") {
    return <MaintenanceCostResults result={visibleResult as MaintenanceCostResponse} />;
  }

  if (lastType === "arinc-ic") {
    return <ArincICResults result={visibleResult as ArincICResponse} />;
  }

  const systemName = stringValue(result.system, "Sistema");
  const t = numberValue(result.t);
  const paired = !isRamResult && numberValue(result.availability) !== null && numberValue(result.R) !== null;
  const metric = paired && basis === "reliability"
    ? {label:"Confiabilidade", caption:"R(t) sem restauração", value:numberValue(result.R)}
    : systemMetric(result);
  const ci = asRecord(result.confidence);
  const availabilityBasis = paired && basis==="availability";
  const series = asArray(ci.curve).map(asArray);
  const components = componentMetrics(result, basis);
  const worstComponent = components[0] ?? null;
  const currentTone = toneFor(metric.value);
  const gap = metric.value !== null ? metric.value - 0.95 : null;

  return (
    <section className="panel-section results-panel">
      <div className="results-header">
        <div>
          <span className="panel-kicker">{lastType || "analise"}</span>
          <h3>{systemName}</h3>
        </div>
        {t !== null ? <span className="time-pill">t = {formatHours(t)}</span> : null}
      </div>

      {!isRamResult && t!==null && ci.level!=null && <ConfidenceControls key={system+"-"+t}
        system={systemName} time={t} ci={ci} result={result}
        visible={bandsVisible} toggle={setBandsVisible}/>}
      {paired && <>
        <label className="ranking-title">Base dos cartões e da criticidade
          <select aria-label="Base de criticidade" value={basis}
            onChange={e=>setBasis(e.target.value==="reliability"?"reliability":"availability")}>
            <option value="availability">Disponibilidade</option>
            <option value="reliability">Confiabilidade</option>
          </select>
        </label>
        <p className="muted">{basis==="availability"
          ? "A estimada pela intensidade atual de falhas e pelo MTTR. Sem reparo, A(t) = R(t)."
          : "R(t) considera que os componentes que falham não retornam durante a missão."}</p>
      </>}
      <div className="results-tabs" role="tablist" aria-label="Resultados">
        <button
          type="button"
          className={activeTab === "overview" ? "active" : ""}
          onClick={() => setActiveTab("overview")}
        >
          Resultado
        </button>
        <button
          type="button"
          className={activeTab === "structure" ? "active" : ""}
          onClick={() => setActiveTab("structure")}
          disabled={!hasSummary}
        >
          Estrutura
        </button>
        <button
          type="button"
          className={activeTab === "components" ? "active" : ""}
          onClick={() => setActiveTab("components")}
        >
          Componentes
        </button>
        <button
          type="button"
          className={activeTab === "life" ? "active" : ""}
          onClick={() => setActiveTab("life")}
          disabled={!selectedFit}
        >
          Life Data
        </button>
      </div>

      {activeTab === "overview" ? (
        <div className="result-tab-panel">
          {isRamResult ? (
            <RamReportView result={result} components={components} curve={availabilityCurve} />
          ) : (
            <>
              <div className={`system-score score-${currentTone}`}>
                <div>
                  <span>{metric.label}</span>
                  <strong>{formatPercent(metric.value)}</strong>
                  <small>{metric.caption} · meta 95,00%</small>
                </div>
                <StatusBadge tone={currentTone} />
              </div>

              {ci.level!=null && <div className="fit-section">
                <strong>{intervalName(ci)} · {availabilityBasis?"A aprox.":"R(t)"} · {limits(availabilityBasis?ci.availability:ci.R,false,ci.side)}</strong>
                <small style={{display:"block"}}>{methodName(ci)} · ajuste selecionado{availabilityBasis?" · MTTR fixo":""}</small>
                {ci.small_sample===true && <small>Amostra pequena em pelo menos um ativo. Limites aproximados.</small>}
                {!availabilityBasis && <p>F(t) · {formatPercent(numberValue(result.F))} · IC {limits(ci.F,false,ci.side)}</p>}
                {!availabilityBasis && series.length>1 && <LifeCurveChart title="Confiabilidade do sistema" subtitle="Sem restauração"
                  points={series.map(p=>({time:Number(p[0]),reliability:Number(p[1]),hazard:null}))}
                  settings={ci} visible={bandsVisible} bands={series.map(p=>numberArray(p[2]))} field="reliability" missionTime={t}/>}
              </div>}
              {typeof ci.reason==="string" && <p>{ci.reason}</p>}
              <div className="result-summary-grid">
                <SummaryTile label="Gap da meta" value={formatPercentPoints(gap)} />
                <SummaryTile label="Componentes" value={formatCount(components.length)} />
                <SummaryTile label="Maior criticidade" value={worstComponent?.name ?? "-"} />
                <SummaryTile label="Status" value={statusLabel(currentTone)} />
              </div>
            </>
          )}

          {components.length > 0 ? (
            <div className="compact-critical-list">
              <div className="ranking-title">
                <span>Top criticos</span>
                <button type="button" onClick={() => setActiveTab("components")}>Ver todos</button>
              </div>
              {components.slice(0, 3).map((component, index) => (
                <ComponentCompactRow
                  key={component.name}
                  component={component}
                  index={index}
                  onOpenLife={() => {
                    setSelectedFitName(component.name);
                    setActiveTab("life");
                  }}
                  hasFit={fitModels.some((fit) => fit.name === component.name)}
                />
              ))}
            </div>
          ) : (
            <p className="muted">Sem componentes detalhados nesta resposta.</p>
          )}
        </div>
      ) : null}

      {activeTab === "components" ? (
        components.length > 0 ? (
          <div className="component-ranking">
            <div className="ranking-title">
              <span>Componentes</span>
              <small>ordenados por criticidade</small>
            </div>
            {components.map((component, index) => (
              <ComponentCompactRow
                key={component.name}
                component={component}
                index={index}
                onOpenLife={() => {
                  setSelectedFitName(component.name);
                  setActiveTab("life");
                }}
                hasFit={fitModels.some((fit) => fit.name === component.name)}
              />
            ))}
          </div>
        ) : (
          <p className="muted">Sem componentes detalhados nesta resposta.</p>
        )
      ) : null}

      {activeTab === "structure" && hasSummary ? (
        <div className="summary-tree" role="tree" aria-label="Sumário hierárquico do sistema">
          <SummaryGate node={summaryRoot} depth={0} />
        </div>
      ) : null}

      {activeTab === "life" && selectedFit ? (
        <FitPanel key={selectedFit.name} visible={bandsVisible}
          fit={selectedFit}
          fits={fitModels}
          selectedName={selectedFit.name}
          onSelect={setSelectedFitName}
          missionTime={t}
        />
      ) : null}
    </section>
  );
}

function AvailabilityChart({ curve }: { curve: RamAvailabilityCurve }) {
  const width = 360;
  const height = 180;
  const left = 42;
  const right = 12;
  const top = 14;
  const bottom = 30;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const tMin = curve.times[0];
  const tMax = curve.times[curve.times.length - 1];
  const observedMin = Math.min(...curve.low, ...curve.mean);
  const observedMax = Math.max(...curve.high, ...curve.mean);
  const padding = Math.max((observedMax - observedMin) * 0.18, 0.0005);
  const yMin = Math.max(0, observedMin - padding);
  const yMax = Math.min(1, Math.max(observedMax + padding, yMin + 0.001));
  const x = (time: number) => left + ((time - tMin) / Math.max(tMax - tMin, 1)) * plotWidth;
  const y = (value: number) => top + ((yMax - value) / Math.max(yMax - yMin, 0.000001)) * plotHeight;
  const meanPoints = curve.times.map((time, index) => `${x(time)},${y(curve.mean[index])}`).join(" ");
  const bandPoints = [
    ...curve.times.map((time, index) => `${x(time)},${y(curve.high[index])}`),
    ...curve.times.map((time, index) => `${x(time)},${y(curve.low[index])}`).reverse(),
  ].join(" ");
  const middle = (yMin + yMax) / 2;

  return (
    <section className="availability-chart" aria-label="Curva de disponibilidade RAM">
      <div className="availability-chart-heading">
        <div><strong>Disponibilidade A(t)</strong><small>Faixa do intervalo de confiança</small></div>
        <span><i /> média</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Disponibilidade ao longo do horizonte da missão">
        <title>Curva de disponibilidade RAM ao longo do tempo</title>
        {[yMin, middle, yMax].map((value) => (
          <g key={value}>
            <line className="availability-grid-line" x1={left} x2={width - right} y1={y(value)} y2={y(value)} />
            <text className="availability-axis-label" x={left - 6} y={y(value) + 3} textAnchor="end">{formatChartPercent(value)}</text>
          </g>
        ))}
        <polygon className="availability-confidence-band" points={bandPoints} />
        <polyline className="availability-mean-line" points={meanPoints} />
        <text className="availability-axis-label" x={left} y={height - 8} textAnchor="start">{formatCompactHours(tMin)}</text>
        <text className="availability-axis-title" x={(left + width - right) / 2} y={height - 7} textAnchor="middle">Tempo</text>
        <text className="availability-axis-label" x={width - right} y={height - 8} textAnchor="end">{formatCompactHours(tMax)}</text>
      </svg>
    </section>
  );
}

function SummaryGate({ node, depth }: { node: Record<string, unknown>; depth: number }) {
  const blocks = asArray(node.blocks).map(asRecord);
  const children = asArray(node.children).map(asRecord);
  return (
    <section className="summary-branch" style={{ "--summary-depth": depth } as React.CSSProperties} role="treeitem">
      <div className={`summary-node summary-gate score-${toneFor(numberValue(node.R_t))}`}>
        <span className="summary-node-kind">Gate</span>
        <div><strong>{stringValue(node.name, "Gate")}</strong><small>{stringValue(node.gate_type, "-").toUpperCase()}</small></div>
        <b>{formatPercent(numberValue(node.R_t))}</b>
      </div>
      <div className="summary-children" role="group">
        {blocks.map((block, index) => <SummaryBlock key={`${stringValue(block.name, "block")}-${index}`} node={block} />)}
        {children.map((child, index) => (
          <SummaryGate key={`${stringValue(child.name, "gate")}-${index}`} node={child} depth={depth + 1} />
        ))}
      </div>
    </section>
  );
}

function SummaryBlock({ node }: { node: Record<string, unknown> }) {
  const modes = asArray(node.failure_modes).map(asRecord);
  return (
    <article className="summary-block">
      <div className={`summary-node score-${toneFor(numberValue(node.R_t))}`}>
        <span className="summary-node-kind">Bloco</span>
        <div>
          <strong>{stringValue(node.name, "Bloco")}</strong>
          <small>{stringValue(node.model_type, "-").replace(/_/g, " ")} · {stringValue(node.dist, "-")}</small>
          <small>
            falha: {stringValue(node.failure_process, "-").replace(/_/g, " ")} · reparo: {stringValue(node.repair_process, "-").replace(/_/g, " ")}
          </small>
        </div>
        <b>{formatPercent(numberValue(node.R_t))}</b>
      </div>
      {modes.map((mode, index) => (
        <div className="summary-mode" key={`${stringValue(mode.name, "modo")}-${index}`}>
          <span>Modo de falha</span>
          <div><strong>{stringValue(mode.name, "-")}</strong><small>{stringValue(mode.dist, "-")}</small></div>
          <b>{formatPercent(numberValue(mode.R_t))}</b>
        </div>
      ))}
    </article>
  );
}

function SummaryTile({ label, value }: { label: string; value: string }) {
  return (
    <span className="summary-tile">
      <small>{label}</small>
      <strong>{value}</strong>
    </span>
  );
}

function StatusBadge({ tone }: { tone: Tone }) {
  return <span className={`status-badge score-${tone}`}>{statusLabel(tone)}</span>;
}

function RamReportView({
  result,
  components,
  curve,
}: {
  result: Record<string, unknown>;
  components: ComponentMetric[];
  curve: RamAvailabilityCurve | null;
}) {
  const mission = numberValue(result.T_missao) ?? numberValue(result.t);
  const aMean = numberValue(result.A_mean);
  const rFinal = numberValue(result.mission_success) ?? lastNumber(result.R_mean);
  const interval = (lo:unknown,hi:unknown) =>
    formatPercent(lastNumber(lo))+" a "+formatPercent(lastNumber(hi));
  const confidence = formatPercent(numberValue(result.confidence));
  const aFinal = curve ? curve.mean[curve.mean.length - 1] : lastNumber(result.A_mean_curve);
  const enfSystem = numberValue(result.ENF_system);
  const mttr = numberValue(result.MTTR_sim);
  const available = mission !== null && aMean !== null ? mission * aMean : null;
  const unavailable = mission !== null && aMean !== null ? mission * (1 - aMean) : null;
  const mtbf = mission !== null && enfSystem !== null && enfSystem > 0 ? mission / enfSystem : null;
  const ramRows = ramComponentRows(result, components, mission);

  return (
    <section className="ram-report" aria-label="Resultados RAM">
      <div className="ram-report-title">
        <strong>Resultados da Simulação</strong>
        <span>Visão do Sistema</span>
      </div>
      <div className="ram-report-grid">
        <table className="ram-kpi-table">
          <tbody>
            <RamMetricRow label="Disponibilidade média na missão" value={formatPercent(aMean)} />
            {result.A_mean_ci!=null && <RamMetricRow label={`IC ${confidence} · média (Hoeffding)`} value={limits(result.A_mean_ci)} />}
            <RamMetricRow label="Faixa das trajetórias" value={`${formatPercent(numberValue(result.A_p_lo))} a ${formatPercent(numberValue(result.A_p_hi))}`} />
            <RamMetricRow label={`Disponibilidade em ${formatHours(mission)}`} value={formatPercent(aFinal)} />
            <RamMetricRow label={`IC ${confidence} · disponibilidade`} value={interval(result.A_p_lo_curve,result.A_p_hi_curve)} />
            <RamMetricRow label="Missão sem interrupção" value={formatPercent(rFinal)} />
            <RamMetricRow label={`IC ${confidence} · missão`} value={interval(result.R_p_lo,result.R_p_hi)} />
            <RamMetricRow label="Missões sem parada" value={formatCount(numberValue(result.uninterrupted_runs))+" / "+formatCount(numberValue(result.n_sim))} />
            <RamMetricRow label="Paradas esperadas do sistema" value={formatDecimal(enfSystem, 2)} />
            <RamMetricRow label="Reparo médio dos itens (h)" value={formatDecimal(mttr, 2)} />
            <RamMetricRow label="Horas por parada sistêmica" value={formatDecimal(mtbf, 2)} />
            <tr className="ram-section-row"><th colSpan={2}>Tempo Disponível/Indisponível do Sistema</th></tr>
            <RamMetricRow label="Tempo Disponível (h)" value={formatDecimal(available, 2)} />
            <RamMetricRow label="Tempo Indisponível Total (h)" value={formatDecimal(unavailable, 2)} />
          </tbody>
        </table>
        {curve ? <RamCurveChart result={result} curve={curve} /> : null}
      </div>
      <p className="muted">Uma falha de componente só interrompe a missão quando o sistema perde a função. Reparos podem restabelecer a operação, mas não apagam uma parada anterior.</p>
      {ramRows.length > 0 ? (
        <div className="ram-items-wrap">
          <div className="ram-items-title">Resultados por Item</div>
          <table className="ram-items-table">
            <thead>
              <tr>
                <th>Item</th>
                <th>Fração do tempo parado dos itens</th>
                <th>A média</th><th>A final</th>
                <th># Falhas Esperadas</th>
                <th># Paradas do Sistema</th>
                <th>Tempo Indisponível</th>
                <th>Tempo Disponível</th>
                <th># Manutenções Corretivas</th>
              </tr>
            </thead>
            <tbody>
              {ramRows.map((row) => (
                <tr key={row.name}>
                  <td>{row.name}</td>
                  <td>{formatPercent(row.importance)}</td>
                  <td>{formatPercent(row.availability)}</td><td>{formatPercent(row.final)}</td>
                  <td>{formatDecimal(row.enf, 2)}</td>
                  <td>{formatDecimal(row.systemStops, 2)}</td>
                  <td>{formatDecimal(row.unavailable, 2)}</td>
                  <td>{formatDecimal(row.available, 2)}</td>
                  <td>{formatDecimal(row.corrective, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

function RamMetricRow({ label, value }: { label: string; value: string }) {
  return (
    <tr>
      <th>{label}</th>
      <td>{value}</td>
    </tr>
  );
}

function RamCurveChart({ result, curve }: { result: Record<string, unknown>; curve: RamAvailabilityCurve }) {
  const rMean = numberArray(result.R_mean);
  const width = 420;
  const height = 260;
  const left = 46;
  const right = 18;
  const top = 26;
  const bottom = 34;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const tMin = curve.times[0];
  const tMax = curve.times[curve.times.length - 1];
  const x = (time: number) => left + ((time - tMin) / Math.max(tMax - tMin, 1)) * plotWidth;
  const y = (value: number) => top + ((1 - value) / 1) * plotHeight;
  const band=(low:number[],high:number[],color:string)=>{
    if(low.length!==curve.times.length||high.length!==low.length)return null;
    const edge=(values:number[])=>values.map((v,i)=>[x(curve.times[i]),y(v)]);
    return <polygon fill={color} opacity=".24" points={[...edge(low),...edge(high).reverse()].join(" ")}/>;
  };
  const aPoints = curve.times.map((time, index) => `${x(time)},${y(curve.mean[index])}`).join(" ");
  const rPoints = rMean.length === curve.times.length
    ? curve.times.map((time, index) => `${x(time)},${y(rMean[index])}`).join(" ")
    : "";

  return (
    <section className="ram-chart" aria-label="Disponibilidade e confiabilidade por tempo">
      <strong>Disponibilidade e missão sem interrupção</strong>
      <small>Faixas de Wilson · IC pontual {formatPercent(numberValue(result.confidence))} · erro de Monte Carlo com parâmetros fixos</small>
      <div><span style={{color:"#1d4ed8"}}>Azul · A(t)</span> / <span style={{color:"#14532d"}}>Verde · Sem parada</span></div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Disponibilidade e missão sem parada">
        <title>Disponibilidade e missão sem interrupção</title>
        {[0, 0.2, 0.4, 0.6, 0.8, 1].map((value) => (
          <g key={value}>
            <line className="ram-chart-grid" x1={left} x2={width - right} y1={y(value)} y2={y(value)} />
            <text className="ram-chart-label" x={left - 7} y={y(value) + 4} textAnchor="end">{formatNumber(value)}</text>
          </g>
        ))}
        {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
          const tx = tMin + (tMax - tMin) * ratio;
          return (
            <g key={ratio}>
              <line className="ram-chart-grid vertical" x1={x(tx)} x2={x(tx)} y1={top} y2={height - bottom} />
              <text className="ram-chart-label" x={x(tx)} y={height - 12} textAnchor="middle">{formatCount(tx)}</text>
            </g>
          );
        })}
        {band(curve.low,curve.high,"#1d4ed8")}
        {band(numberArray(result.R_p_lo),numberArray(result.R_p_hi),"#14532d")}
        {rPoints ? <polyline className="ram-r-line" points={rPoints} /> : null}
        <polyline className="ram-a-line" points={aPoints} />
        <text className="ram-chart-axis" x={(left + width - right) / 2} y={height - 1} textAnchor="middle">Tempo (h)</text>
        <text className="ram-chart-axis vertical" x={13} y={(top + height - bottom) / 2} textAnchor="middle">Probabilidade</text>
      </svg>
    </section>
  );
}

function ComponentCompactRow({
  component,
  index,
  onOpenLife,
  hasFit,
}: {
  component: ComponentMetric;
  index: number;
  onOpenLife: () => void;
  hasFit: boolean;
}) {
  const tone = toneFor(component.value);
  return (
    <article className={`component-compact-row score-${tone}`}>
      <div className="component-rank">#{index + 1}</div>
      <div className="component-main">
        <div className="component-row-title">
          <strong>{component.name}</strong>
          <StatusBadge tone={tone} />
        </div>
        <span>{component.modelType}</span>
        <small>{component.detail}</small>
      </div>
      <div className="component-row-metric">
        <strong>{component.label} {formatPercent(component.value)}</strong>
        {component.ib!==null && <small>IB {formatNumber(component.ib)}</small>}
        <small>CI {formatNumber(component.ci)}</small>
        <button type="button" onClick={onOpenLife} disabled={!hasFit}>Life Data</button>
      </div>
    </article>
  );
}

function methodName(ci:Record<string,unknown>){
  return ci.method==="lr"?"Likelihood Ratio":"Fisher Matrix";
}

function intervalName(ci:Record<string,unknown>){
  const label=ci.side==="lower"?"LIC":ci.side==="upper"?"LSC":"IC";
  return label+" "+Math.round(Number(ci.level)*100)+"%";
}

function limits(raw:unknown, rate=false, side:unknown="both") {
  const pair=numberArray(raw);
  if(pair.length!==2)return "indisponível";
  const selected=side==="lower"?[pair[0]]:side==="upper"?[pair[1]]:pair;
  return selected.map(v=>{
    if(rate)return v.toLocaleString("pt-BR",{maximumSignificantDigits:4});
    if(v>0 && v<.00005)return "<0,005%";
    if(v<1 && v>.99995)return ">99,995%";
    return formatPercent(v);
  }).join(" a ");
}

function FitPanel({
  visible,
  fit,
  fits,
  selectedName,
  onSelect,
  missionTime,
}: {
  visible:boolean;
  fit: FitModel;
  fits: FitModel[];
  selectedName: string;
  onSelect: (name: string) => void;
  missionTime: number | null;
}) {
  const crow = asRecord(fit.ci.crow);
  const growth = asRecord(crow.growth);
  const hasGrowth = Boolean(growth.curves);
  const frozen = crow.scenario==="rga_frozen";
  const [alpha,setAlpha] = useState(.05);
  const critical = numberValue(asRecord(growth.cvm_critical)[String(alpha)]);
  const cvm = numberValue(growth.cvm_crow);
  const trendDecision = (p:unknown) => {
    const value=numberValue(p);
    return value==null ? "—" : value<alpha ? "Tendência significativa" : "Sem evidência suficiente";
  };
  const [chart,setChart] = useState<keyof typeof growthTitles | "reliability" | "hazard">(
    hasGrowth ? "rate" : "reliability"
  );
  const current = hasGrowth || chart==="hazard" ? chart : "reliability";
  const bound = (v:unknown, rate=true) => limits(v,rate,fit.ci.side);
  const rows = (items:[string,string][]) => items.map(([label,value])=>
    <div className="fit-row" key={label}><span>{label}</span><strong>{value}</strong></div>);
  const stat = (v:unknown) => numberValue(v)?.toLocaleString("pt-BR",{maximumSignificantDigits:5}) ?? "—";
  return (
    <section className="fit-panel" aria-label="Ajuste do modelo">
      <div className="fit-titlebar">
        <strong>Life Data</strong>
        <span className={fit.warning ? "fit-status warn" : "fit-status"} aria-label={fit.warning || "Ajuste sem alerta"} />
      </div>

      <div className="fit-section">
        <div className="fit-section-heading">
          <strong>Modelo</strong>
          <span title="Distribuicao escolhida pela API">i</span>
        </div>
        <label className="fit-select">
          <span>Componente</span>
          <select value={selectedName} onChange={(event) => onSelect(event.target.value)}>
            {fits.map((item) => (
              <option value={item.name} key={item.name}>{item.name}</option>
            ))}
          </select>
        </label>
        <div className="fit-distribution">{fit.distributionType}</div>
      </div>

      <div className="fit-section">
        <div className="fit-section-heading">
          <strong>Configuração</strong>
        </div>
        <div className="fit-settings">
          {fit.settings.map((setting) => (
            <span key={setting}>{setting}</span>
          ))}
        </div>
      </div>

      <div className="fit-section">
        <div className="fit-section-heading dark">
          <strong>Resumo do ajuste</strong>
        </div>
        <div className="fit-table">
          <div className="fit-table-title">Parâmetros</div>
          {fit.parameters.map((param) => (
            <div className="fit-row" key={param.label}>
              <span>{param.label}</span>
              <strong>{param.value}</strong>
            </div>
          ))}
          <div className="fit-table-title">{fit.repairable?"Fim da observação":"Indicadores"}</div>
          {fit.summary.map((item) => (
            <div className="fit-row" key={item.label}>
              <span>{item.label}</span>
              <strong>{item.value}</strong>
            </div>
          ))}
          {fit.warning ? <p className={fit.adRejected === false ? "fit-diagnostic" : "fit-warning"}>{fit.warning}</p> : null}
        </div>
      </div>

      <div className="fit-section">
        <label className="fit-select">
          <span>Gráfico</span>
          <select value={current} onChange={e=>setChart(e.target.value as typeof chart)}>
            {hasGrowth && <optgroup label="Histórico e projeção">
              {Object.entries(growthTitles).map(([k,v])=><option value={k} key={k}>{v}</option>)}
            </optgroup>}
            {fit.lifeCurve.length>1 && <optgroup label="Missão">
              <option value="reliability">Confiabilidade R(t)</option>
              <option value="hazard">{frozen?"Intensidade fixa ρ(T)":fit.repairable?"Intensidade na missão ρ(T + t)":"Taxa de risco h(t)"}</option>
            </optgroup>}
          </select>
        </label>
        {current==="reliability" || current==="hazard" ?
          fit.lifeCurve.length>1 ? <div className="fit-curves">
            <LifeCurveChart
              title={current==="reliability"?"Confiabilidade R(t)":frozen?"Intensidade fixa ρ(T)":fit.repairable?"Intensidade ρ(T + t)":"Taxa de risco h(t)"}
              subtitle={current==="hazard"?"Falhas por hora":fit.repairable?"Sem falhas nos próximos t h":"Probabilidade de sobrevivência"}
              points={fit.lifeCurve} settings={fit.ci} visible={visible}
              bands={asArray(fit.ci.bands).map(pair=>numberArray(asArray(pair)[current==="reliability"?0:1]))}
              field={current} missionTime={missionTime}/>
          </div> : <p className="fit-curves-empty">Recalcule para visualizar as curvas.</p>
          : <GrowthPanel data={growth} chart={current} visible={visible} side={String(fit.ci.side)}/>}
      </div>

      {fit.ci.level!=null && <details className="fit-section fit-fold">
        <summary>Intervalos de confiança · {intervalName(fit.ci)}</summary>
        <div className="fit-table">
          <div className="fit-table-title">Missão de {formatHours(missionTime)} · {methodName(fit.ci)}</div>
          {rows([["R(t)",bound(fit.ci.R,false)],[frozen?"ρ(T) /h":fit.repairable?"ρ(T + t) /h":"h(t) /h",bound(fit.ci.hazard)]])}
          {fit.ci.availability!=null && rows([["A · MTTR fixo",bound(fit.ci.availability,false)]])}
          {fit.ci.crow!=null && <>
            <div className="fit-table-title">Crow · exposição de {formatHours(numberValue(crow.exposure))}</div>
            {rows([["β",bound(crow.beta)],["Falhas Λ(T)",bound(crow.cumulative)],
              ["Intensidade acum. /h",bound(crow.cumulative_rate)],["MTBF instantâneo (h)",bound(crow.mtbf)],
              ["ρ(T) · Crow /h",bound(crow.scenario==null ? null : crow.intensity)],
              ["ρ(T) · Fisher /h",bound(crow.intensity_fisher)],
              ["ρ(T) · Bonferroni /h",bound(crow.intensity_bonferroni ?? crow.intensity)]])}
            <small>β e Λ(T) por qui-quadrado. MTBF por Crow. Bonferroni é conservador.</small>
          </>}
          {Number(fit.ci.events)<10 && <small>Poucas falhas. Interprete os limites com cautela.</small>}
          {typeof fit.ci.reason==="string" && <p>{fit.ci.reason}</p>}
        </div>
      </details>}
      {hasGrowth && <details className="fit-section fit-fold">
        <summary>Tendência e aderência</summary>
        <div className="fit-table">
          <label className="fit-select"><span>Significância dos testes</span>
            <select value={alpha} onChange={e=>setAlpha(Number(e.target.value))}>
              {[.01,.05,.10,.15,.20].map(v=><option key={v} value={v}>{Math.round(100*v)}%</option>)}
            </select>
          </label>
          <div className="fit-table-title">Tendência · intensidade constante sob H₀</div>
          {rows([["Duane (1 − β)",stat(growth.duane)],["Eventos no teste",stat(growth.interior)],
            ["Military Handbook · χ²",stat(growth.handbook_stat)],["Graus de liberdade",stat(growth.handbook_df)],
            ["Military Handbook · p",stat(growth.trend_p)],["Decisão · Handbook",trendDecision(growth.trend_p)],
            ["Laplace · Z",stat(growth.laplace_z)],["Laplace · p aprox.",stat(growth.laplace_p)],
            ["Decisão · Laplace",trendDecision(growth.laplace_p)]])}
          <small>Testes bilaterais. Laplace usa aproximação normal, menos precisa em amostras pequenas.</small>
          <div className="fit-table-title">Aderência ao NHPP · Cramér–von Mises</div>
          {rows([["Crow · β corrigido · C²",stat(cvm)],
            [growth.cvm_interpolated?"Crítico interpolado":"Valor crítico",stat(critical)],
            ["Decisão · Crow",critical==null || cvm==null ? "Indisponível" : cvm<critical ? "Não rejeita o ajuste":"Rejeita o ajuste"],
            ["Monte Carlo · W²",stat(growth.cvm)],["Monte Carlo · p",stat(growth.cvm_p)]])}
          <small>Valores críticos para 2 a 100 eventos no teste. Monte Carlo usa 999 réplicas com reestimação de β para 3 a 2.000 eventos. Exige histórico sem lacunas.</small>
          <div className="fit-table-title">Correção de viés</div>
          {rows([["β corrigido",stat(growth.beta_corrected)],["λ recalculado",stat(growth.lambda_corrected)]])}
          <small>Valores para comparação. O diagrama usa máxima verossimilhança.</small>
        </div>
      </details>}
      {hasGrowth && <GrowthSample/>}
    </section>
  );
}

function LifeCurveChart({
  title, subtitle, points, field, missionTime, bands:input=[], settings, visible,
}: {
  title: string;
  subtitle: string;
  points: LifePoint[];
  bands?: number[][];
  settings:Record<string,unknown>;
  visible:boolean;
  field: "reliability" | "hazard";
  missionTime: number | null;
}) {
  const bands=visible?input:[];
  const bound=settings.side==="lower"?0:settings.side==="upper"?1:null;
  const width = 320;
  const height = 170;
  const left = 48;
  const right = 12;
  const top = 12;
  const bottom = 27;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const end = points[points.length - 1].time;
  const values = points.map((point) => point[field]).filter((value): value is number => value !== null && Number.isFinite(value));
  const maximum = field === "reliability" ? 1 : Math.max(...values,...bands.flatMap(b=>bound===null?b:b.slice(bound,bound+1)), 0) * 1.1 || 1;
  const x = (time: number) => left + (time / end) * plotWidth;
  const y = (value: number) => top + (1 - value / maximum) * plotHeight;
  const path = points.reduce((commands, point) => {
    const value = point[field];
    if (value === null || !Number.isFinite(value)) return commands;
    return commands + `${commands ? " L" : "M"}${x(point.time).toFixed(1)} ${y(value).toFixed(1)}`;
  }, "");
  const shading = points.slice(1).map((point,i)=>{
    const a=bands[i], b=bands[i+1];
    if(a?.length!==2||b?.length!==2)return null;
    const l=x(points[i].time), r=x(point.time);
    if(bound!==null)return <line key={i} x1={l} x2={r} y1={y(a[bound])} y2={y(b[bound])} stroke="#0d9488" strokeWidth={1.6}/>;
    return <polygon key={i} fill="#0d9488" opacity=".21" points={[[l,y(a[0])],[l,y(a[1])],[r,y(b[1])],[r,y(b[0])]].join(" ")} />;
  });
  const marker = missionTime !== null && missionTime >= 0 && missionTime <= end ? missionTime : null;

  return (
    <section className="fit-curve-card" aria-label={title}>
      <div className="fit-curve-heading"><strong>{title}</strong><small>{subtitle}</small></div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} de 0 a ${formatCompactHours(end)}`}>
        <title>{title}</title>
        {[0, 0.5, 1].map((fraction) => (
          <g key={fraction}>
            <line className="fit-curve-grid" x1={left} x2={width - right} y1={y(maximum * fraction)} y2={y(maximum * fraction)} />
            <text className="fit-curve-axis" x={left - 5} y={y(maximum * fraction) + 3} textAnchor="end">
              {field === "reliability" ? `${fraction * 100}%` : formatHazardAxis(maximum * fraction)}
            </text>
          </g>
        ))}
        {marker !== null ? <line className="fit-curve-marker" x1={x(marker)} x2={x(marker)} y1={top} y2={height - bottom} /> : null}
        {shading}
        <path className="fit-curve-line" d={path} />
        <text className="fit-curve-axis" x={left} y={height - 7}>0</text>
        <text className="fit-curve-axis" x={width - right} y={height - 7} textAnchor="end">{formatCompactHours(end)}</text>
      </svg>
      {shading.some(Boolean)&&<small className="fit-curve-caption">{bound===null?"Faixa sombreada":"Linha verde"} · {intervalName(settings)} pontual</small>}
      {marker !== null ? <small className="fit-curve-caption">Linha tracejada: t = {formatCompactHours(marker)}</small> : null}
    </section>
  );
}

function systemMetric(result: Record<string, unknown>) {
  const metrics = asRecord(result.metrics);
  const metricType = stringValue(metrics.metric_type, "");
  const value =
    numberValue(result.R_sistema) ??
    numberValue(result.A_mean) ??
    numberValue(result.availability) ??
    numberValue(result.R) ??
    numberValue(metrics.value) ??
    0;

  if (metricType === "availability" || numberValue(result.availability) !== null || numberValue(result.A_mean) !== null) {
    return { label: "Disponibilidade estimada", caption: "A aprox.", value: numberValue(result.availability) ?? value };
  }

  return { label: "Confiabilidade", caption: "R(t)", value };
}

function ramAvailabilityCurve(result: Record<string, unknown>): RamAvailabilityCurve | null {
  const times = numberArray(result.t_points);
  const mean = numberArray(result.A_mean_curve);
  const low = numberArray(result.A_p_lo_curve);
  const high = numberArray(result.A_p_hi_curve);
  if (times.length < 2 || mean.length !== times.length) return null;
  return {
    times,
    mean,
    low: low.length === times.length ? low : mean,
    high: high.length === times.length ? high : mean,
  };
}

export function statusLabel(tone: Tone) {
  if (tone === "good") return "Confiável";
  if (tone === "warn") return "Atenção";
  if (tone === "bad") return "Crítico";
  return "-";
}

function formatPercentPoints(value: number | null) {
  if (value === null || !Number.isFinite(value)) return "-";
  const sign = value > 0 ? "+" : "";
  return `${sign}${(value * 100).toFixed(2).replace(".", ",")} p.p.`;
}

export function componentMetrics(result: Record<string, unknown>, basis = "availability") {
  const availability = numberValue(result.availability)!==null &&
    (basis==="availability" || numberValue(result.R)===null);
  const simulationBlocks = asArray(result.blocks)
    .map((item) => simulationBlockMetric(asRecord(item)))
    .filter(Boolean) as ComponentMetric[];
  if (simulationBlocks.length > 0) {
    return simulationBlocks.sort((a, b) => a.value - b.value);
  }

  const calcBlocks = [
    ...asArray(result.blocks_nr).map((item) => calcBlockMetric(asRecord(item), false, availability)),
    ...asArray(result.blocks_r).map((item) => calcBlockMetric(asRecord(item), true, availability)),
  ].filter(Boolean) as ComponentMetric[];

  if (calcBlocks.length > 0) {
    return calcBlocks.sort((a, b) => (b.ci ?? 0) - (a.ci ?? 0));
  }

  const root = asRecord(result.root);
  return flattenSummaryBlocks(root).sort((a, b) => a.value - b.value);
}

function simulationBlockMetric(block: Record<string, unknown>): ComponentMetric | null {
  const name = stringValue(block.name, "");
  const value = numberValue(block.availability_mean);
  if (!name || value === null) return null;
  const failure = stringValue(block.failure_process, "-").replace(/_/g, " ");
  const repair = stringValue(block.repair_process, "-").replace(/_/g, " ");
  const downtimePercent = numberValue(block.downtime_contrib_pct);
  return {
    name,
    modelType: "RAM Monte Carlo",
    process: `${failure} / ${repair}`,
    value,
    label: "A média",
    detail: `ENF ${formatDecimal(numberValue(block.enf), 2)} · P(falha) ${formatPercent(downtimePercent === null ? null : downtimePercent / 100)}`,
    ib: null,
    ci: null,
  };
}

function ramComponentRows(result: Record<string, unknown>, components: ComponentMetric[], mission: number | null) {
  const blocks = asArray(result.blocks).map(asRecord);
  const unavailableByName = new Map<string, number>();
  blocks.forEach((block) => {
    const name = stringValue(block.name, "");
    const availability = numberValue(block.availability_mean);
    if (!name || mission === null || availability === null) return;
    unavailableByName.set(name, mission * Math.max(0, 1 - availability));
  });
  const totalUnavailable = [...unavailableByName.values()].reduce((sum, value) => sum + value, 0);


  return blocks.map((block) => {
    const name = stringValue(block.name, "-");
    const availability = numberValue(block.availability_mean);
    const enf = numberValue(block.enf);
    const unavailable = unavailableByName.get(name) ?? null;
    const importance = unavailable !== null && totalUnavailable > 0 ? unavailable / totalUnavailable : null;
    const component = components.find((item) => item.name === name);
    return {
      name,
      importance,
      availability,
      enf,
      systemStops: numberValue(block.system_stops),
      final: lastNumber(block.availability_curve),
      unavailable,
      available: mission !== null && availability !== null ? mission * availability : null,
      corrective: component?.process.includes("none") ? 0 : enf,
    };
  }).sort((a, b) => (b.importance ?? 0) - (a.importance ?? 0));
}

function fittingModels(result: Record<string, unknown>, blocks: Map<string, Block>): FitModel[] {
  const nonRepairable = asArray(result.blocks_nr)
    .map((item) => {
      const block = asRecord(item);
      return nonRepairableFit(block, blocks.get(stringValue(block.name, "")));
    })
    .filter(Boolean) as FitModel[];
  const repairable = asArray(result.blocks_r)
    .map((item) => {
      const block = asRecord(item);
      return repairableFit(block, blocks.get(stringValue(block.name, "")));
    })
    .filter(Boolean) as FitModel[];
  return [...nonRepairable, ...repairable];
}

function parseLifeCurve(value: unknown): LifePoint[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!Array.isArray(item) || item.length !== 3) return [];
    const [time, reliability, hazard] = item;
    if (numberValue(time) === null || numberValue(reliability) === null ||
        (hazard !== null && numberValue(hazard) === null)) return [];
    return [{ time: time as number, reliability: reliability as number, hazard: hazard as number | null }];
  });
}

function nonRepairableFit(block: Record<string, unknown>, sourceBlock?: Block): FitModel | null {
  const name = stringValue(block.name, "");
  if (!name) return null;
  const metrics = asRecord(block.metrics);
  const dist = stringValue(block.dist, "-");
  const parsed = parseDistribution(dist);
  const alternatives = asArray(block.aicc_table).map((item) => {
    const alt = asRecord(item);
    return {
      distType: stringValue(alt.dist_type, "-"),
      aicc: numberValue(alt.aicc),
      ad: numberValue(alt.ad),
      adWarn: Boolean(alt.ad_warn),
      p: numberValue(alt.ad_p),
      reason: stringValue(alt.ad_reason, ""),
      selected: Boolean(alt.selected),
    };
  });

  const chosen = alternatives.find(a => a.selected);
  return {
    name,
    ci: asRecord(block.confidence),
    lifeCurve: parseLifeCurve(block.life_curve),
    repairable: false,
    modelType: stringValue(block.model_type, "-"),
    distribution: dist,
    distributionType: parsed.name,
    parameters: parsed.parameters,
    settings: [stringValue(block.fit_method, "MLE"), "SRM", "FM", "MED"],
    summary: [
      { label: "MTTF", value: formatHours(numberValue(metrics.mttf)) },
      { label: `B${formatNumber(numberValue(metrics.bx))}`, value: formatHours(numberValue(metrics.bx_life)) },
      { label: "Hazard t", value: formatNumber(numberValue(metrics.hazard_t)) },
      { label: "R(t)", value: formatPercent(numberValue(block.R_t)) },
      { label: "F/S", value: failureSuspensionLabel(sourceBlock, block) },
    ],
    alternatives,
    adRejected: Boolean(block.ad_warn),
    warning: chosen?.reason ? "AD* inconclusivo · " + chosen.reason :
      chosen?.p != null ? "AD* " + formatNumber(chosen.ad) + " · Bootstrap p = " +
        chosen.p.toFixed(4) + (chosen.adWarn ? " · Ajuste rejeitado a 5%" : " · Sem rejeição a 5%") :
      block.ad_warn ? "Verifique o ajuste dos modos de falha." : null,
  };
}

function repairableFit(block: Record<string, unknown>, sourceBlock?: Block): FitModel | null {
  const name = stringValue(block.name, "");
  if (!name) return null;
  const metrics = asRecord(block.metrics);
  const model = stringValue(block.model, "-");
  const parsed = parseCrowAmsaa(model, metrics);
  const ci = asRecord(block.confidence);
  const crow = asRecord(ci.crow);
  const growth = asRecord(crow.growth);
  const repairDist = stringValue(block.repair_dist, stringValue(metrics.mttr_dist, "-"));

  return {
    name,
    ci: asRecord(block.confidence),
    lifeCurve: parseLifeCurve(block.life_curve),
    repairable: true,
    modelType: stringValue(block.model_type, "-"),
    distribution: model,
    distributionType: "Crow-AMSAA",
    parameters: parsed,
    settings: [
      crow.termination==="time" ? "Time Terminated" : "Failure Terminated",
      "Exposição "+formatHours(numberValue(crow.exposure)),
      (ci.events ?? sourceBlock?.ttf.length ?? "—")+" falhas",
      metrics.mttr==null?"Sem TTR":block.repair_process==="fixed_mttr"?"MTTR fixo":"Reparo ajustado",
    ],
    summary: [
      { label: "Cenário da missão", value: crow.scenario==="rga_frozen" ? "RGA · ρ(T) fixa" :
        crow.scenario==="rga_continued" ? "RGA · continuidade" : "Operação · NHPP" },
      { label: "Tendência estimada", value: stringValue(metrics.trend, "-") },
      { label: "Última falha", value: formatHours(numberValue(crow.last_failure)) },
      { label: "MTBF instantâneo", value: formatHours(numberValue(metrics.mttf_at_t)) },
      { label: "MTBF acumulado", value: formatHours(numberValue(growth.cumulative_mtbf)) },
      { label: "Intensidade ρ(T) /h", value: formatNumber(numberValue(metrics.intensity_at_t)) },
      { label: "Intensidade acum. /h", value: formatNumber(numberValue(growth.cumulative_rate)) },
      { label: "Falhas esperadas Λ(T)", value: formatNumber(numberValue(metrics.expected_failures)) },
      ...(metrics.mttr==null ? [] : [
        { label: "MTTR", value: formatHours(numberValue(metrics.mttr)) },
        { label: "Reparo", value: block.repair_process==="fixed_mttr"?"Fixo":repairDist },
        { label: "A estimada", value: formatPercent(numberValue(metrics.availability)) },
      ]),
    ],
    alternatives: [],
    warning: null,
  };
}

function calcBlockMetric(block: Record<string, unknown>, repairable: boolean, availability: boolean): ComponentMetric | null {
  const metrics = asRecord(block.metrics);
  const name = stringValue(block.name, "");
  if (!name) return null;

  const pair = asRecord(availability ? metrics.availability_importance : metrics.reliability_importance);
  const value = repairable && availability
    ? numberValue(metrics.availability) ?? numberValue(block.R_t) ?? 0
    : numberValue(block.R_t) ?? 0;
  const mttf = repairable ? numberValue(metrics.mttf_at_t) : numberValue(metrics.mttf);
  const mttr = numberValue(metrics.mttr);
  const beta = numberValue(metrics.beta);
  const detail = repairable
    ? [`MTBF inst. ${formatHours(mttf)}`, beta===null?null:`β ${formatNumber(beta)}`, mttr===null?null:`MTTR ${formatHours(mttr)}`].filter(Boolean).join(" · ")
    : `MTTF ${formatHours(mttf)} · ${stringValue(block.dist, "-")}`;

  return {
    name,
    modelType: stringValue(block.model_type, "-"),
    process: processLabel(block),
    value,
    label: availability ? "A" : "R",
    detail,
    crow: repairable ? {
      age:numberValue(asRecord(asRecord(block.confidence).crow).exposure),
      beta, trend:stringValue(metrics.trend,""), mtbf:mttf, mttr
    } : undefined,
    ib: numberValue(pair.birnbaum) ?? numberValue(metrics.birnbaum_importance),
    ci: numberValue(pair.criticality) ?? numberValue(metrics.criticality_importance),
  };
}

function flattenSummaryBlocks(node: Record<string, unknown>): ComponentMetric[] {
  const own = asArray(node.blocks).map((item) => {
    const block = asRecord(item);
    return {
      name: stringValue(block.name, ""),
      modelType: stringValue(block.model_type, "-"),
      process: processLabel(block),
      value: numberValue(block.R_t) ?? 0,
      label: "R/A",
      detail: stringValue(block.dist, "-"),
      ib: null,
      ci: null,
    };
  }).filter((item) => item.name);

  const children = asArray(node.children).flatMap((child) => flattenSummaryBlocks(asRecord(child)));
  return [...own, ...children];
}

function processLabel(block: Record<string, unknown>) {
  const failure = stringValue(block.failure_process, "-").replace(/_/g, " ");
  const repair = stringValue(block.repair_process, "-").replace(/_/g, " ");
  return `falha: ${failure} · reparo: ${repair}`;
}

function parseDistribution(value: string) {
  const match = value.match(/^([^(]+)\((.*)\)$/);
  if (!match) {
    return {
      name: value || "-",
      parameters: [{ label: "Modelo", value }],
    };
  }

  return {
    name: match[1].trim(),
    parameters: parseParameterList(match[2]),
  };
}

function parseCrowAmsaa(model: string, metrics: Record<string, unknown>) {
  const lambda = numberValue(metrics.lambda_), beta = numberValue(metrics.beta);
  if (lambda !== null && beta !== null) {
    const options = {maximumSignificantDigits: 7};
    return [{label:"Lambda",value:lambda.toLocaleString("pt-BR",options)},
            {label:"Beta",value:beta.toLocaleString("pt-BR",options)}];
  }
  const parsed = parseDistribution(model);
  if (parsed.parameters.length > 0 && parsed.parameters[0].label !== "Modelo") {
    return parsed.parameters;
  }
  return [
    { label: "Lambda", value: formatNumber(numberValue(metrics.lambda_)) },
    { label: "Beta", value: formatNumber(numberValue(metrics.beta)) },
  ];
}

function parseParameterList(value: string) {
  const parts = value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);

  const parameters = parts.map((part) => {
    const [rawLabel, ...rawValue] = part.split("=");
    const label = normalizeParameterName(rawLabel.trim());
    return {
      label,
      value: rawValue.join("=").trim() || "-",
    };
  });

  return parameters.length > 0 ? parameters : [{ label: "Parametros", value: value || "-" }];
}

function normalizeParameterName(value: string) {
  return value
    .replace("β", "Beta")
    .replace("η", "Eta")
    .replace("μ_ln", "Mu ln")
    .replace("σ_ln", "Sigma ln")
    .replace("μ", "Mu")
    .replace("σ", "Sigma")
    .replace("λ", "Lambda")
    .replace(/^beta$/i, "Beta")
    .replace(/^eta$/i, "Eta")
    .replace(/^lambda_$/i, "Lambda");
}

function failureSuspensionLabel(sourceBlock: Block | undefined, block: Record<string, unknown>) {
  if (sourceBlock) {
    return `${formatCount(sourceBlock.ttf.length)} / ${formatCount(sourceBlock.suspended.length)}`;
  }
  const failures = numberValue(block.failures) ?? numberValue(block.n_failures);
  const suspensions = numberValue(block.suspensions) ?? numberValue(block.n_suspensions);
  if (failures !== null || suspensions !== null) {
    return `${formatCount(failures)} / ${formatCount(suspensions)}`;
  }
  return "-";
}

export function toneFor(value: number | null): Tone {
  if (value === null) return "muted";
  if (value >= 0.9) return "good";
  if (value >= 0.7) return "warn";
  return "bad";
}

export function formatPercent(value: number | null) {
  if (value === null || !Number.isFinite(value)) return "-";
  if (value>0 && value<.00005) return (value*100).toLocaleString("pt-BR",{maximumSignificantDigits:3,notation:value<1e-7?"scientific":"standard"})+"%";
  if (value<1 && value>.99995) return ">99,995%";
  return `${(value * 100).toFixed(2).replace(".", ",")}%`;
}

function formatHours(value: number | null) {
  if (value === null || !Number.isFinite(value)) return "-";
  return `${value.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h`;
}

function formatHazardAxis(value: number) {
  if (value !== 0 && Math.abs(value) < 0.001) return value.toExponential(1).replace(".", ",");
  return formatNumber(value);
}

function formatNumber(value: number | null) {
  if (value === null || !Number.isFinite(value)) return "-";
  return value.toLocaleString("pt-BR", { maximumFractionDigits: 4 });
}

function formatDecimal(value: number | null, digits: number) {
  if (value === null || !Number.isFinite(value)) return "-";
  return value.toLocaleString("pt-BR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatCount(value: number | null) {
  if (value === null || !Number.isFinite(value)) return "-";
  return value.toLocaleString("pt-BR", { maximumFractionDigits: 0 });
}

function formatChartPercent(value: number) {
  const digits = value >= 0.99 ? 2 : 1;
  return `${(value * 100).toFixed(digits).replace(".", ",")}%`;
}

function formatCompactHours(value: number) {
  return `${value.toLocaleString("pt-BR", { maximumFractionDigits: 0 })} h`;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function numberArray(value: unknown): number[] {
  if (!Array.isArray(value) || !value.every((item) => typeof item === "number" && Number.isFinite(item))) return [];
  return value as number[];
}

function lastNumber(value: unknown) {
  const values = numberArray(value);
  return values.length > 0 ? values[values.length - 1] : null;
}

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function stringValue(value: unknown, fallback: string) {
  return typeof value === "string" && value.trim() ? value : fallback;
}
