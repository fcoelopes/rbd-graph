import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, getErrorMessage } from "../../api/client";
import "./lifetime.css";

type Result = {
  repairable: boolean;
  rows: { name: string; survival: number | null; failure: number | null; bx: number | null }[];
};
type Props = { system: string; initial: string; save: () => Promise<void>; close: () => void };
const percent = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 5 });
const hours = new Intl.NumberFormat("pt-BR", { maximumSignificantDigits: 7 });

export function LifetimeDialog({ system, initial, save, close }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [x, setX] = useState("10");
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);

  async function calculate(form: HTMLFormElement) {
    const params = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      await save();
      const response = await api.get<Result>("/systems/" + encodeURIComponent(system) + "/lifetime", { params });
      setResult(response.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return createPortal(<dialog className="life-dialog" ref={dialog} onCancel={close} aria-labelledby="life-title">
    <header><h2 id="life-title">Probabilidade condicional e vida Bx</h2>
      <button type="button" onClick={close} aria-label="Fechar">×</button></header>
    <p>Dada a sobrevivência até a idade t, qual a chance de sobreviver ou falhar nas próximas Δt horas?</p>
    <form onChange={() => { setResult(undefined); setError(""); }}
      onSubmit={event => { event.preventDefault(); void calculate(event.currentTarget); }}>
      <fieldset disabled={busy}>
        <label>Idade t (h)<input name="age" type="number" required min="0" step="any" defaultValue="0" /></label>
        <label>Intervalo Δt (h)<input name="interval" type="number" required min="0" step="any" defaultValue={Number(initial.replace(",", ".")) || 1000} /></label>
        <label>Falhas x (%)<input name="x" type="number" required min="0" max="100" step="any" value={x} onChange={e => setX(e.target.value)} /></label>
        <button>{busy ? "Calculando…" : "Calcular"}</button>
      </fieldset>
    </form>
    <p>Bx é o tempo desde o início da missão até x% de falhas acumuladas. Use Δt positivo e 0 &lt; x &lt; 100.</p>
    {error && <p role="alert">{error}</p>}
    {result && <section aria-live="polite">
      <table><thead><tr><th>Sistema e blocos</th><th>Sobreviver</th><th>Falhar</th><th>B{Number(x).toLocaleString("pt-BR", {maximumSignificantDigits: 12})} (h)</th></tr></thead>
        <tbody>{result.rows.map((row, i) => <tr key={i}>
          <th>{i ? row.name : "Sistema · " + system}</th>
          <td>{row.survival === null ? "—" : percent.format(row.survival)}</td>
          <td>{row.failure === null ? "—" : percent.format(row.failure)}</td>
          <td>{row.bx === null ? "Não atingido" : hours.format(row.bx)}</td>
        </tr>)}</tbody>
      </table>
      {result.rows.some(row => row.survival === null) && <p>— Probabilidade indefinida porque R(t) chegou a zero no cálculo.</p>}
      {result.repairable && <p>Para reparáveis, a missão começa na idade acumulada do histórico. t é adicional e a curva considera a próxima falha, sem restauração durante a missão.</p>}
    </section>}
  </dialog>, document.body);
}
