import { createPortal } from "react-dom";
import type { BlockReliabilityPreview } from "../../utils/block-reliability-preview";

type Props = { name: string; preview: BlockReliabilityPreview; left: number; top: number };
const width = 360;
const height = 226;
export const blockTooltipWidth = width + 24;
export const blockTooltipHeight = height + 58;
const plot = { left: 32, right: 10, top: 10, bottom: 22 };

function formatHours(value: number) {
  return `${Math.round(value).toLocaleString("pt-BR")} h`;
}

function formatReliability(value: number) {
  return `${(value * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
}

export function BlockReliabilityTooltip({ name, preview, left, top }: Props) {
  const maxTime = preview.points[preview.points.length - 1].time;
  const x = (time: number) => plot.left + (time / maxTime) * (width - plot.left - plot.right);
  const y = (reliability: number) => plot.top + (1 - reliability) * (height - plot.top - plot.bottom);
  const line = preview.points.map((point) => `${x(point.time)},${y(point.reliability)}`).join(" ");
  const last = preview.points[preview.points.length - 1];
  const fill = `${preview.points.map((point, index) => `${index === 0 ? "M" : "L"} ${x(point.time)} ${y(point.reliability)}`).join(" ")} L ${x(last.time)} ${height - plot.bottom} L ${x(preview.points[0].time)} ${height - plot.bottom} Z`;
  const mission = preview.missionTime !== null && preview.missionTime <= maxTime ? preview.missionTime : null;
  const missionValue = mission === null ? null : (() => {
    const nextIndex = preview.points.findIndex((point) => point.time >= mission);
    if (nextIndex <= 0) return preview.points[0].reliability;
    const previous = preview.points[nextIndex - 1];
    const next = preview.points[nextIndex];
    const fraction = (mission - previous.time) / (next.time - previous.time);
    return previous.reliability + fraction * (next.reliability - previous.reliability);
  })();

  return createPortal(
    <div className="block-reliability-tooltip" role="tooltip" style={{ left, top, width: blockTooltipWidth }}>
      <div className="block-reliability-tooltip-heading">
        <strong>{name}</strong><span>Confiabilidade R(t)</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Curva de confiabilidade de ${name} até ${formatHours(maxTime)}`}>
        {[1, 0.5, 0].map((level) => (
          <g key={level}>
            <line className="preview-grid" x1={plot.left} x2={width - plot.right} y1={y(level)} y2={y(level)} />
            <text className="preview-axis-label" x={plot.left - 5} y={y(level) + 3} textAnchor="end">{Math.round(level * 100)}%</text>
          </g>
        ))}
        <path className="preview-area" d={fill} />
        <polyline className="preview-line" points={line} />
        {mission !== null && <>
          <line className="preview-mission" x1={x(mission)} x2={x(mission)} y1={plot.top} y2={height - plot.bottom} />
          {missionValue !== null && <circle className="preview-point" cx={x(mission)} cy={y(missionValue)} r="3.5" />}
        </>}
        <text className="preview-axis-label" x={plot.left} y={height - 5}>0</text>
        <text className="preview-axis-label" x={width - plot.right} y={height - 5} textAnchor="end">{formatHours(maxTime)}</text>
      </svg>
      <div className="block-reliability-tooltip-footer">
        {preview.missionTime !== null && preview.missionReliability !== null
          ? `Missão ${formatHours(preview.missionTime)} · R(t) ${formatReliability(preview.missionReliability)}`
          : preview.repairable ? "Sem falhas nos próximos t h" : "Probabilidade de sobrevivência"}
      </div>
    </div>,
    document.body,
  );
}
