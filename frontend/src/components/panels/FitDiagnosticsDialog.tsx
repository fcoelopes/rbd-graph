import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getFitDiagnostics, saveFitDistribution, type FitDiagnostics, type LifetimeFamily } from "../../api/fitDiagnostics";
import { getErrorMessage } from "../../api/client";
import "./fit-diagnostics.css";

const names: Record<LifetimeFamily, string> = { weibull: "Weibull 2P", lognormal: "Lognormal", normal: "Normal", exponential: "Exponencial" };
const colors: Record<LifetimeFamily, string> = { weibull: "#2464a6", lognormal: "#16836a", normal: "#8a59a7", exponential: "#e08025" };
const fmt = (value: number | null, digits = 3) => value == null ? "—" : value.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
type Props = { system: string; block: string; mode?: string; onClose: () => void; onSaved: () => void };

export function FitDiagnosticsDialog({ system, block, mode, onClose, onSaved }: Props) {
  const [result, setResult] = useState<FitDiagnostics | null>(null);
  const [choice, setChoice] = useState<LifetimeFamily | "">("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const dialog = useRef<HTMLElement>(null);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(""); setResult(null);
    getFitDiagnostics(system, block, mode).then(data => {
      if (active) { setResult(data); setChoice(data.selected_distribution ?? ""); }
    }).catch(err => { if (active) setError(getErrorMessage(err)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [system, block, mode]);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.querySelector<HTMLButtonElement>("button")?.focus();
    return () => { if (previous?.isConnected) previous.focus(); };
  }, []);

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !saving) { event.preventDefault(); event.stopPropagation(); onClose(); }
      // Prevent the editor's Delete/Backspace shortcuts while a modal is open.
      if (event.key === "Delete" || event.key === "Backspace") {
        event.stopPropagation();
        if (!(event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement)) event.preventDefault();
      }
      if (event.key === "Tab") {
        const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>("button:not(:disabled), select:not(:disabled)") ?? []);
        const first = controls[0], last = controls[controls.length - 1];
        if (first && last && (!controls.includes(document.activeElement as HTMLElement) || (event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last))) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
        }
      }
    }
    document.addEventListener("keydown", handleKey, true);
    return () => document.removeEventListener("keydown", handleKey, true);
  }, [onClose, saving]);

  async function save(distribution: LifetimeFamily | null) {
    setSaving(true); setError("");
    try {
      await saveFitDistribution(system, block, distribution, mode);
      onSaved(); onClose();
    } catch (err) { setError(getErrorMessage(err)); }
    finally { setSaving(false); }
  }

  const preview = result?.candidates.find(item => item.dist_type === (choice || result.recommended_distribution));
  const rejected = result?.candidates.every(item => item.ad_p != null && item.ad_warn);
  return createPortal(
    <div className="dialog-backdrop fit-diagnostic-backdrop" onMouseDown={() => !saving && onClose()}>
      <section ref={dialog} className="parameter-dialog fit-diagnostic-dialog" role="dialog" aria-modal="true" aria-labelledby="fit-diagnostic-title" onMouseDown={event => event.stopPropagation()}>
        <header className="parameter-dialog-header">
          <div><h2 id="fit-diagnostic-title">Diagnóstico de ajuste</h2><p>{block}{mode ? ` · ${mode}` : ""} · Dados salvos · MLE (quando disponível)</p></div>
          <button type="button" aria-label="Fechar diagnóstico" disabled={saving} onClick={onClose}>×</button>
        </header>
        {loading && <p role="status">Ajustando distribuições e calibrando Anderson-Darling…</p>}
        {error && <p className="fit-diagnostic-error" role="alert">{error}</p>}
        {result && <>
          <div className="fit-diagnostic-metrics">
            <div><span>Falhas</span><strong>{result.failures}</strong></div>
            <div><span>Suspensões{mode ? " (incl. outros modos)" : ""}</span><strong>{result.suspensions}</strong></div>
            <div><span>Significância</span><strong>{fmt(result.significance * 100, 0)}%</strong></div>
          </div>
          <div className="fit-diagnostic-table-wrap">
            <table className="fit-diagnostic-table">
              <thead><tr><th>Distribuição</th><th>AICc</th><th>ΔAICc</th><th>AD*</th><th>p-valor</th><th>Diagnóstico</th></tr></thead>
              <tbody>{result.candidates.map(item => (
                <tr key={item.dist_type} className={item.dist_type === preview?.dist_type ? "fit-diagnostic-chosen" : ""}>
                  <td><strong>{names[item.dist_type]}</strong>{item.dist_type === result.recommended_distribution && <small>Menor AICc</small>}{item.selected && <small>{result.has_prior && result.selected_distribution == null ? "Referência MLE" : "Em uso"}</small>}{item.fit_method !== "MLE" && <small>{item.fit_method}</small>}</td>
                  <td>{fmt(item.aicc, 1)}</td><td>{fmt(item.delta_aicc, 1)}</td><td>{fmt(item.ad)}</td><td>{fmt(item.ad_p)}</td>
                  <td><span className={`fit-diagnostic-tag ${item.ad_p == null ? "unknown" : item.ad_warn ? "bad" : "ok"}`}>{item.ad_p == null ? "Inconclusivo" : item.ad_warn ? "Rejeitada" : "Não rejeitada"}</span>{item.ad_reason && <small>{item.ad_reason}</small>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {result.unavailable.length > 0 && <p className="fit-diagnostic-note">Sem ajuste/AICc disponível: {result.unavailable.map(f => names[f]).join(", ")}.</p>}
          <h3>Distribuição acumulada de falhas</h3>
          <FitChart result={result} chosen={preview?.dist_type} />
          <p className="fit-diagnostic-note">Empírica: Kaplan–Meier (1 − R̂). AD* calibrado por bootstrap paramétrico; não rejeitar não comprova a adequação do modelo. Censura sem mecanismo conhecido: p-valor inconclusivo. A seleção AICc é relativa aos candidatos.</p>
          {result.has_prior && <p className="fit-diagnostic-alert">Este modo possui prior Bayesiano. O ranking mostra ajustes MLE aos dados atuais, não o posterior. A escolha manual usa MLE; voltar ao automático restaura o fluxo Bayesiano existente.</p>}
          {rejected && <p className="fit-diagnostic-alert">Todos os modelos disponíveis foram rejeitados. O cálculo permanece possível, mas revise os dados e a adequação física dos modelos.</p>}
          {!result.selected_available && <p className="fit-diagnostic-alert">A distribuição manual salva não está disponível para os dados atuais. Escolha uma alternativa ou volte ao automático.</p>}
          <label className="fit-diagnostic-choice"><span>Modelo usado no cálculo</span>
            <select value={choice} disabled={saving} onChange={event => setChoice(event.target.value as LifetimeFamily | "")}>
              <option value="">Automático (AICc{result.has_prior ? " / prior" : ""})</option>
              {result.candidates.map(item => <option key={item.dist_type} value={item.dist_type}>{names[item.dist_type]} (manual)</option>)}
              {result.selected_distribution && !result.selected_available && <option value={result.selected_distribution} disabled>{names[result.selected_distribution]} (indisponível)</option>}
            </select>
          </label>
          {choice && preview?.ad_warn && <p className="fit-diagnostic-alert">O ajuste selecionado foi rejeitado a 5%. Aplicar mesmo assim fará o RBD usar esse modelo.</p>}
          {preview && <p className="fit-diagnostic-note">Parâmetros: {Object.entries(preview.params).map(([key, value]) => `${key} = ${value.toLocaleString("pt-BR", { maximumSignificantDigits: 6 })}`).join(" · ")}</p>}
        </>}
        <footer className="parameter-dialog-actions">
          <button type="button" disabled={saving} onClick={onClose}>Fechar</button>
          {!loading && !result && <button type="button" disabled={saving} onClick={() => void save(null)}>Restaurar automático</button>}
          {result && <button type="button" className="primary-action" disabled={saving || (choice !== "" && !preview) || choice === (result.selected_distribution ?? "")} onClick={() => void save(choice || null)}>{saving ? "Salvando…" : "Aplicar seleção"}</button>}
        </footer>
      </section>
    </div>, document.body
  );
}

function FitChart({ result, chosen }: { result: FitDiagnostics; chosen?: LifetimeFamily }) {
  const maxTime = Math.max(1e-9, result.empirical[result.empirical.length - 1]?.[0] ?? 0);
  const x = (t: number) => 50 + t / maxTime * 660;
  const y = (f: number) => 185 - f * 160;
  const step = result.empirical.map(([t, f], i) => i ? `H ${x(t)} V ${y(f)}` : `M ${x(t)} ${y(f)}`).join(" ");
  return <div className="fit-diagnostic-chart">
    <svg role="img" aria-label="Comparação da distribuição acumulada empírica e das distribuições ajustadas" viewBox="0 0 735 220">
      {[0, .25, .5, .75, 1].map(f => <g key={f}><line x1="50" x2="710" y1={y(f)} y2={y(f)} className="fit-diagnostic-gridline" /><text x="43" y={y(f) + 4} textAnchor="end">{f * 100}%</text></g>)}
      {[0, .25, .5, .75, 1].map(f => <text key={f} x={x(f * maxTime)} y="200" textAnchor="middle">{(f * maxTime).toLocaleString("pt-BR", { maximumSignificantDigits: 4 })}</text>)}
      <text x="380" y="218" textAnchor="middle">Tempo (h)</text>
      {result.candidates.map(item => <polyline key={item.dist_type} points={item.curve.map(([t, f]) => `${x(t)},${y(f)}`).join(" ")} fill="none" stroke={colors[item.dist_type]} strokeWidth={chosen === item.dist_type ? 3 : 1.7} opacity={chosen === item.dist_type ? 1 : .8} />)}
      <path d={step} fill="none" stroke="#334155" strokeWidth="2.2" strokeDasharray="5 3" />
    </svg>
    <div className="fit-diagnostic-legend"><span><i style={{ background: "#334155" }} />Empírica (KM)</span>{result.candidates.map(item => <span key={item.dist_type}><i style={{ background: colors[item.dist_type] }} />{names[item.dist_type]}</span>)}</div>
  </div>;
}
