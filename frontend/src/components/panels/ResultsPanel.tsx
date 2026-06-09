import { useResultsStore } from "../../store/results";

export function ResultsPanel() {
  const { lastType, lastResult } = useResultsStore();

  if (!lastResult) {
    return (
      <section className="panel-section">
        <h3>Resultado</h3>
        <p className="muted">Execute uma analise para ver os dados aqui.</p>
      </section>
    );
  }

  return (
    <section className="panel-section">
      <h3>Resultado: {lastType}</h3>
      <pre className="result-json">{JSON.stringify(lastResult, null, 2)}</pre>
    </section>
  );
}
