import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { TerminalSquare, X } from "lucide-react";
import { commandHelp, parseRbdCommand, type RbdCommand } from "../../utils/rbd-command";

type Entry = { id: number; text: string; kind: "command" | "output" | "error" };

export function CommandConsole({ system, open, busy, onClose, onExecute }: {
  system: string;
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onExecute: (command: RbdCommand) => Promise<string>;
}) {
  const [input, setInput] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const [entries, setEntries] = useState<Entry[]>([{ id: 0, text: "Digite help para ver os comandos disponíveis.", kind: "output" }]);
  const [executing, setExecuting] = useState(false);
  const nextId = useRef(1);
  const inputRef = useRef<HTMLInputElement>(null);
  const outputRef = useRef<HTMLDivElement>(null);

  useEffect(() => { if (open) inputRef.current?.focus(); }, [open]);
  useEffect(() => { outputRef.current?.scrollTo({ top: outputRef.current.scrollHeight }); }, [entries, open]);
  useEffect(() => {
    setInput("");
    setHistory([]);
    setEntries([{ id: nextId.current++, text: `Contexto: ${system}. Digite help para ver os comandos.`, kind: "output" }]);
  }, [system]);

  function append(text: string, kind: Entry["kind"]) {
    setEntries((current) => [...current, { id: nextId.current++, text, kind }].slice(-100));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (executing || busy || !input.trim()) return;
    const line = input.trim();
    setInput("");
    setHistory((current) => [...current, line].slice(-100));
    setHistoryIndex(-1);
    append(`> ${line}`, "command");
    try {
      const command = parseRbdCommand(line, system);
      if (command.kind === "clear") {
        setEntries([]);
        return;
      }
      if (command.kind === "help") {
        append(commandHelp, "output");
        return;
      }
      setExecuting(true);
      append(await onExecute(command), "output");
    } catch (error) {
      append(error instanceof Error ? error.message : "Não foi possível executar o comando.", "error");
    } finally {
      setExecuting(false);
      inputRef.current?.focus();
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") onClose();
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    const next = event.key === "ArrowUp"
      ? Math.min(history.length - 1, historyIndex + 1)
      : Math.max(-1, historyIndex - 1);
    setHistoryIndex(next);
    setInput(next < 0 ? "" : history[history.length - 1 - next]);
  }

  if (!open) return null;
  return (
    <section className="command-console" aria-label="Terminal de comandos RBD">
      <div className="command-console-header">
        <div><TerminalSquare size={16} /><strong>CLI RBD</strong><span>{system}</span></div>
        <button type="button" onClick={onClose} aria-label="Fechar terminal"><X size={16} /></button>
      </div>
      <div className="command-console-output" ref={outputRef} role="log" aria-live="polite">
        {entries.map((entry) => <pre className={`command-line command-line-${entry.kind}`} key={entry.id}>{entry.text}</pre>)}
      </div>
      <form onSubmit={(event) => void submit(event)} className="command-console-form">
        <span aria-hidden="true">&gt;</span>
        <input
          ref={inputRef}
          aria-label="Comando RBD"
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={system === "Sistemas" ? 'rbd system create "SYS_TESTE"' : "rbd gate add G_ROOT --type series"}
          autoComplete="off"
          spellCheck={false}
          disabled={busy || executing}
        />
        <button type="submit" disabled={busy || executing || !input.trim()}>Executar</button>
      </form>
    </section>
  );
}
