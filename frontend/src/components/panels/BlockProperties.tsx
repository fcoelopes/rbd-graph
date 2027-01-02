import {VersionsDialog} from "./VersionsDialog";
import { JournalDialog } from "./JournalDialog";
import { listBlocks } from "../../api/blocks";
import {epochs,intervals} from "../../utils/crow";
import { useEffect, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { FitDiagnosticsDialog } from "./FitDiagnosticsDialog";
import { updateBlock, type BlockUpdatePayload } from "../../api/blocks";
import { createFailureMode, deleteFailureMode, listFailureModes, updateFailureMode, type FailureMode } from "../../api/failureModes";
import { getErrorMessage } from "../../api/client";
import type { Block, BlockModelType } from "../../types/api";

type BlockPropertiesProps = {
  system: string;
  block: Block;
  onSaved: (block: Block) => void;
  onDelete: (block: Block) => void;
  onModesChanged: () => void;
  gateNames: string[];
  currentGateName: string | null;
  onConnectToGate: (gateName: string) => void;
  connectionBusy: boolean;
};

const modelOptions: Array<{ value: BlockModelType; label: string }> = [
  { value: "non_repairable", label: "Não reparável (sem retorno)" },
  { value: "replaceable", label: "Substituível (troca após falha)" },
  { value: "failure_modes", label: "Modos de falha (sem retorno)" },
  { value: "repairable_crow", label: "Reparável (Crow-AMSAA)" },
  { value: "repairable_failure_modes", label: "Modos de falha (com retorno)" },
];

const repairPolicies = ["perfect_repair", "minimal_repair", "imperfect_kijima_i", "imperfect_kijima_ii"];

export function BlockProperties({ system, block, onSaved, onDelete, onModesChanged, gateNames, currentGateName, onConnectToGate, connectionBusy }: BlockPropertiesProps) {
  const [history,showHistory]=useState(false);
  const [journal,openJournal]=useState<{mode:string;variables:boolean}|null>(null);
  const dirty=useRef(false);
  function actions(mode=""){
    function show(variables:boolean){
      if(dirty.current||modeDraft){
        setError("Salve as alterações pendentes no bloco antes de abrir o histórico.");
        return;
      }
      openJournal({mode,variables});
    }
    return <div style={{display:"flex",gap:6,flexWrap:"wrap"}}>
      <button type="button" className="compact-button" disabled={isSaving||modeBusy} onClick={()=>show(false)}>+ Registrar falha</button>
      <button type="button" className="compact-button" disabled={isSaving||modeBusy} onClick={()=>show(true)}>Covariáveis</button>
    </div>;
  }
  async function refreshJournal(){
    openJournal(null);
    onModesChanged();
    try{
      const updated=(await listBlocks(system)).find(b=>b.name===block.name);
      if(!updated)throw Error("Bloco não encontrado.");
      onSaved(updated);
    }catch(e){setError("Registro salvo. Reabra o sistema para atualizar os dados. "+getErrorMessage(e))}
  }
  const [form, setForm] = useState(() => blockToForm(block));
  const [targetGateName, setTargetGateName] = useState(currentGateName ?? "");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const hasRepairProcess = modelHasRepairProcess(form.model_type);
  const crow = form.model_type === "repairable_crow";
  const cumulative = crow && form.format === "tte";
  let preview = "";
  if (crow) {
    try {
      const gaps = intervals(parseTimeRows(form.ttf, "Tempos", true), cumulative);
      if (gaps.length) preview = gaps.length + " eventos · última falha em " +
        gaps.reduce((a,b)=>a+b,0).toLocaleString("pt-BR",{maximumFractionDigits:8}) + " h";
    } catch (e) { preview = (e as Error).message; }
  }
  const usesModes = modelUsesFailureModes(form.model_type);
  const [modes, setModes] = useState<FailureMode[]>([]);
  const [modesLoading, setModesLoading] = useState(true);
  const [modeDraft, setModeDraft] = useState<ModeDraft | null>(null);
  const [editingMode, setEditingMode] = useState<string | null>(null);
  const [modeBusy, setModeBusy] = useState(false);
  const [modeError, setModeError] = useState("");
  const [modeStatus, setModeStatus] = useState("");
  const [diagnostic, setDiagnostic] = useState<{ mode?: string } | null>(null);

  useEffect(() => {
    setTargetGateName(currentGateName ?? "");
  }, [block.name, currentGateName]);

  useEffect(() => {
    dirty.current=false;
    setForm(blockToForm(block));
    setError("");
    setStatus("");
  }, [block]);
  useEffect(()=>openJournal(null),[block.name]);

  useEffect(() => {
    let active = true;
    setModes([]);
    setDiagnostic(null);
    setModesLoading(true);
    setModeDraft(null);
    setModeError("");
    setModeStatus("");
    listFailureModes(system, block.name)
      .then((loaded) => { if (active) setModes(loaded); })
      .catch((err) => { if (active) setModeError(getErrorMessage(err)); })
      .finally(() => { if (active) setModesLoading(false); });
    return () => { active = false; };
  }, [system, block]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setStatus("");

    if (!usesModes && modelUsesFailureModes(block.model_type)) {
      if (modesLoading || modeError) {
        setError("Aguarde carregar os modos de falha antes de mudar o tipo.");
        return;
      }
      if (modes.length > 0) {
        setError("Exclua os modos de falha antes de mudar para um tipo sem modos.");
        return;
      }
    }

    let payload: BlockUpdatePayload;
    try {
      payload = formToPayload(form);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dados invalidos.");
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updateBlock(system, block.name, payload);
      onSaved(updated);
      setStatus("Bloco atualizado.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="panel-section block-editor-panel">
      <div className="panel-editor-header">
        <div>
          <span className="panel-kicker">bloco selecionado</span>
          <h3>{block.name}</h3>
        </div>
        <button type="button" className="danger-action" onClick={() => onDelete(block)} disabled={isSaving}>
          Excluir
        </button>
      </div>

      {(block.model_type === "non_repairable" || block.model_type === "replaceable") && (
        <button type="button" className="compact-button fit-diagnostic-trigger" disabled={isSaving} onClick={() => setDiagnostic({})}>Diagnóstico de ajuste</button>
      )}
      <button type="button" className="compact-button" onClick={()=>showHistory(true)}>Histórico e versões</button>
      {history&&<VersionsDialog key={block.name} block={block.name} system={system} onClose={()=>showHistory(false)}/>}
      {!modelUsesFailureModes(block.model_type)&&actions()}
      {journal&&<JournalDialog system={system} block={block} {...journal} onClose={()=>openJournal(null)} onSaved={refreshJournal}/>}
      {diagnostic && <FitDiagnosticsDialog system={system} block={block.name} mode={diagnostic.mode} onClose={() => setDiagnostic(null)} onSaved={onModesChanged} />}
      <div className="block-gate-assignment">
        <label htmlFor={`block-gate-${block.name}`}>Gate do bloco</label>
        <div>
          <select
            id={`block-gate-${block.name}`}
            value={targetGateName}
            onChange={(event) => setTargetGateName(event.target.value)}
            disabled={connectionBusy || gateNames.length === 0}
          >
            <option value="">Selecione um gate</option>
            {gateNames.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
          <button
            type="button"
            onClick={() => onConnectToGate(targetGateName)}
            disabled={connectionBusy || !targetGateName || targetGateName === currentGateName}
          >
            {currentGateName ? "Mover" : "Conectar"}
          </button>
        </div>
        {!currentGateName && <small>{gateNames.length ? "Bloco ainda não conectado." : "Crie um gate para conectar este bloco."}</small>}
      </div>

      <form className="block-editor-form" onChange={()=>{dirty.current=true}} onSubmit={handleSubmit}>
        <label>
          <span>Nome</span>
          <input value={form.name} onChange={(event) => setField("name", event.target.value)} disabled={isSaving} />
        </label>

        <label>
          <span>Tipo de comportamento</span>
          <select value={form.model_type} onChange={(event) => setField("model_type", event.target.value)}>
            {modelOptions.map((modelType) => (
              <option value={modelType.value} key={modelType.value}>{modelType.label}</option>
            ))}
          </select>
        </label>

        {!usesModes ? (
          <>
            {crow && <>
              <label>Formato dos tempos
                <select value={form.format} disabled={isSaving} onChange={event=>{
                  try {
                    const gaps = intervals(parseTimeRows(form.ttf,"Tempos",true),cumulative);
                    const format = event.target.value;
                    setForm({...form,format,ttf:rowsFromValues(format==="tte"?epochs(gaps):gaps)});
                    setError("");
                  } catch (e) { setError((e as Error).message); }
                }}>
                  <option value="tbf">TBF · intervalos</option>
                  <option value="tte">TTE · tempos acumulados</option>
                </select>
              </label>
              <small>Trocar o formato converte os dados. Salvo em TBF.</small>
              <label>Colar coluna de tempos (h)
                <textarea rows={2} disabled={isSaving} placeholder="Cole para substituir a tabela" value=""
                  readOnly onPaste={e=>{
                    e.preventDefault();
                    const text=e.clipboardData.getData("text").trim();
                    if(!text) return;
                    const values=text.split(/[;\s]+/);
                    if(values.length>100000) return setError("Máximo de 100.000 eventos.");
                    dirty.current=true;
                    setForm({...form,ttf:values.map(v=>makeTimeRow(v))});
                  }}/>
              </label>
              <output>{preview}</output>
              <label>Cenário da missão
                <select disabled={isSaving} value={form.scenario} onChange={e=>setField("scenario",e.target.value)}>
                  <option value="operational">Operação · sistema reparável</option>
                  <option value="rga_continued">RGA · continuar melhorias</option>
                  <option value="rga_frozen">RGA · configuração demonstrada</option>
                </select>
              </label>
              <small>{form.scenario==="rga_frozen"
                ? "Sem novas melhorias. A intensidade permanece em ρ(T) durante a missão."
                : form.scenario==="rga_continued"
                ? "Prolonga a fase de ensaio com a mesma tendência de crescimento ou deterioração."
                : "Assume reparo mínimo e mantém a tendência observada na idade operacional."}</small>
              <label>Encerramento do ensaio
                <select disabled={isSaving} value={form.termination} onChange={e=>setField("termination",e.target.value)}>
                  <option value="failure">Failure Terminated · por falha</option>
                  <option value="time">Time Terminated · por tempo</option>
                </select>
              </label>
              {form.termination==="time" ? <>
                <label>Exposição total (h)
                  <input required disabled={isSaving} inputMode="decimal" value={form.observationEnd}
                    onChange={e=>setField("observationEnd",e.target.value)} placeholder="Ex. 700"/>
                </label>
                <small>Inclua as horas de operação sem falhas após o último evento. A missão começa no fim dessa exposição.</small>
              </> : <small>O último evento encerra a observação. A missão começa nesse instante.</small>}
            </>}
            <TimeSheet
              label={crow ? (cumulative ? "TTE (h)" : "TBF (h)") : "TTF (h)"}
              rows={form.ttf}
              disabled={isSaving}
              showQuantity={!cumulative}
              onChange={(index, field, value) => setTimeRow("ttf", index, field, value)}
              onAdd={() => addTimeRow("ttf")}
              onRemove={(index) => removeTimeRow("ttf", index)}
            />
            {form.model_type !== "repairable_crow" ? (
              <TimeSheet
                label="Suspensões (h)"
                rows={form.suspended}
                disabled={isSaving}
                showQuantity
                onChange={(index, field, value) => setTimeRow("suspended", index, field, value)}
                onAdd={() => addTimeRow("suspended")}
                onRemove={(index) => removeTimeRow("suspended", index)}
              />
            ) : null}
          </>
        ) : null}

        {hasRepairProcess ? (
          <>
            <TimeSheet
              label={crow ? "TTR opcional · 1 valor = MTTR fixo (h)" : form.model_type === "replaceable" ? "Tempo de troca / retorno (h)" : "Tempos de reparo / TTR (h)"}
              rows={form.repair_times}
              disabled={isSaving}
              onChange={(index, field, value) => setTimeRow("repair_times", index, field, value)}
              onAdd={() => addTimeRow("repair_times")}
              onRemove={(index) => removeTimeRow("repair_times", index)}
            />

            <label>
              <span>Política de restauração</span>
              <select value={form.repair_policy} onChange={(event) => setField("repair_policy", event.target.value)}>
                {repairPolicies.map((policy) => (
                  <option value={policy} key={policy}>{policy}</option>
                ))}
              </select>
            </label>

            <label>
              <span>Efetividade q</span>
              <input
                type="number"
                min="0"
                max="1"
                step="0.01"
                value={form.repair_effectiveness_q}
                onChange={(event) => setField("repair_effectiveness_q", event.target.value)}
              />
            </label>
          </>
        ) : null}

        <div className="form-grid-2">
          <label>
            <span>Feasibility</span>
            <input
              type="number"
              min="0"
              max="0.999"
              step="0.01"
              value={form.feasibility}
              onChange={(event) => setField("feasibility", event.target.value)}
            />
          </label>
          <label>
            <span>R max</span>
            <input
              type="number"
              min="0.001"
              max="1"
              step="0.001"
              value={form.r_max}
              onChange={(event) => setField("r_max", event.target.value)}
            />
          </label>
        </div>

        <div className="form-grid-2">
          <label>
            <span>Custo PMM / preventivo (Cp)</span>
            <input
              type="number"
              min="0.01"
              step="any"
              value={form.custo_pmm}
              onChange={(event) => setField("custo_pmm", event.target.value)}
              placeholder="Custo da ação planejada"
            />
          </label>
          <label>
            <span>Custo corretivo (Cf)</span>
            <input type="number" min="0.01" step="any" value={form.corrective_cost}
              onChange={(event) => setField("corrective_cost", event.target.value)} placeholder="Custo após falha" />
          </label>
        </div>
        <label>
          <span>Código BOM</span>
          <input value={form.codigo_bom} onChange={(event) => setField("codigo_bom", event.target.value)} />
        </label>

        {error && <p className="form-error">{error}</p>}
        {status && !error && <p className="status-message">{status}</p>}

        <button type="submit" className="primary-action" disabled={isSaving || modeBusy}>
          {isSaving ? "Salvando..." : "Salvar bloco"}
        </button>
      </form>

      {usesModes ? (
        <div className="failure-modes-section">
          <div className="failure-modes-heading">
            <div>
              <span className="panel-kicker">falhas concorrentes</span>
              <h4>Modos de falha</h4>
            </div>
            <button type="button" className="time-sheet-add" disabled={modesLoading || modeBusy || isSaving || block.model_type !== form.model_type}
              onClick={() => { setEditingMode(null); setModeDraft(emptyModeDraft()); setModeError(""); setModeStatus(""); }}>
              <Plus size={15} aria-hidden="true" /> Adicionar
            </button>
          </div>
          {block.model_type !== form.model_type ? (
            <p className="failure-modes-hint">Salve o tipo do bloco para cadastrar modos.</p>
          ) : (
            <>
              <p className="failure-modes-hint">Cada modo tem nome, TTF e suspensões próprios. O cálculo combina os modos deste bloco.</p>
              {modesLoading ? <p className="failure-modes-hint">Carregando modos...</p> : null}
              {!modesLoading && modes.length === 0 && !modeDraft ? <p className="failure-modes-empty">Nenhum modo cadastrado. Adicione o primeiro modo para informar suas falhas.</p> : null}
              {modes.map((mode) => (
                <div className="failure-mode-card" key={mode.name}>
                  <div className="failure-mode-card-top">
                    <div><strong>{mode.name}</strong><small>{mode.ttf.length} TTF · {mode.suspended.length} suspensões</small></div>
                    <button type="button" className="failure-mode-edit" disabled={modeBusy} onClick={() => {
                      setEditingMode(mode.name);
                      setModeDraft(modeToDraft(mode));
                      setModeError(""); setModeStatus("");
                    }}>Editar</button>
                  </div>
                  <button type="button" className="compact-button fit-diagnostic-trigger" disabled={modeBusy} onClick={() => setDiagnostic({ mode: mode.name })}>Diagnóstico de ajuste</button>
                  {actions(mode.name)}
                  {editingMode === mode.name && modeDraft ? renderModeDraft() : null}
                </div>
              ))}
              {modeDraft && editingMode === null ? <div className="failure-mode-card">{renderModeDraft()}</div> : null}
            </>
          )}
          {modeError ? <p className="form-error" role="alert">{modeError}</p> : null}
          {modeStatus && !modeError ? <p className="status-message" role="status">{modeStatus}</p> : null}
        </div>
      ) : null}
    </section>
  );

  function renderModeDraft() {
    if (!modeDraft) return null;
    return (
      <div className="failure-mode-editor">
        <label className="failure-mode-name">
          <span>Nome do modo</span>
          <input value={modeDraft.name} disabled={modeBusy} placeholder="Ex.: vazamento, curto-circuito"
            onChange={(event) => setModeDraft((current) => current ? { ...current, name: event.target.value } : current)} />
        </label>
        <TimeSheet label="TTF deste modo (h)" rows={modeDraft.ttf} disabled={modeBusy} showQuantity
          onChange={(index, field, value) => setModeTimeRow("ttf", index, field, value)}
          onAdd={() => addModeTimeRow("ttf")} onRemove={(index) => removeModeTimeRow("ttf", index)} />
        <TimeSheet label="Suspensões deste modo (h)" rows={modeDraft.suspended} disabled={modeBusy} showQuantity
          onChange={(index, field, value) => setModeTimeRow("suspended", index, field, value)}
          onAdd={() => addModeTimeRow("suspended")} onRemove={(index) => removeModeTimeRow("suspended", index)} />
        <div className="failure-mode-actions">
          <button type="button" className="primary-action" disabled={modeBusy} onClick={saveMode}>
            {modeBusy ? "Salvando..." : editingMode ? "Salvar modo" : "Criar modo"}
          </button>
          <button type="button" className="failure-mode-edit" disabled={modeBusy}
            onClick={() => { setModeDraft(null); setEditingMode(null); setModeError(""); }}>Cancelar</button>
          {editingMode ? <button type="button" className="failure-mode-delete" disabled={modeBusy} onClick={removeMode}>Excluir modo</button> : null}
        </div>
      </div>
    );
  }

  function setModeTimeRow(field: "ttf" | "suspended", index: number, column: "value" | "quantity", value: string) {
    setModeDraft((current) => current ? {
      ...current,
      [field]: current[field].map((row, rowIndex) => rowIndex === index ? { ...row, [column]: value } : row),
    } : current);
  }

  function addModeTimeRow(field: "ttf" | "suspended") {
    setModeDraft((current) => current ? { ...current, [field]: [...current[field], makeTimeRow()] } : current);
  }

  function removeModeTimeRow(field: "ttf" | "suspended", index: number) {
    setModeDraft((current) => current ? { ...current,
      [field]: current[field].length === 1
        ? [{ ...current[field][0], value: "", quantity: "1" }]
        : current[field].filter((_, rowIndex) => rowIndex !== index),
    } : current);
  }

  async function saveMode() {
    if (!modeDraft) return;
    setModeError(""); setModeStatus("");
    let payload;
    try {
      const name = modeDraft.name.trim();
      if (!name || name.includes("/")) throw new Error("Informe um nome de modo sem '/'.");
      const ttf = parseTimeRows(modeDraft.ttf, "TTF do modo", true);
      if (!ttf.length) throw new Error("Informe ao menos um TTF para o modo.");
      payload = { name, ttf, suspended: parseTimeRows(modeDraft.suspended, "Suspensões do modo", true) };
    } catch (err) {
      setModeError(err instanceof Error ? err.message : "Dados inválidos.");
      return;
    }
    setModeBusy(true);
    try {
      const saved = editingMode
        ? await updateFailureMode(system, block.name, editingMode, payload)
        : await createFailureMode(system, block.name, payload);
      setModes((current) => [...current.filter((mode) => mode.name !== editingMode), saved].sort((a, b) => a.name.localeCompare(b.name)));
      setModeDraft(null); setEditingMode(null);
      setModeStatus(`Modo '${saved.name}' salvo.`);
      onModesChanged();
    } catch (err) {
      setModeError(getErrorMessage(err));
    } finally {
      setModeBusy(false);
    }
  }

  async function removeMode() {
    if (!editingMode || !window.confirm(`Excluir o modo '${editingMode}'?`)) return;
    setModeBusy(true); setModeError(""); setModeStatus("");
    try {
      await deleteFailureMode(system, block.name, editingMode);
      setModes((current) => current.filter((mode) => mode.name !== editingMode));
      setModeDraft(null); setEditingMode(null);
      setModeStatus("Modo excluído.");
      onModesChanged();
    } catch (err) {
      setModeError(getErrorMessage(err));
    } finally {
      setModeBusy(false);
    }
  }

  function setField(field: Exclude<keyof BlockForm, TimeField>, value: string) {
    if (field === "model_type" && cumulative && value !== "repairable_crow") {
      try {
        setForm({...form,model_type:value,format:"tbf",ttf:rowsFromValues(intervals(parseTimeRows(form.ttf,"TTE",true),true))});
      } catch (e) { setError((e as Error).message); }
      return;
    }
    setForm((current) => ({ ...current, [field]: value }));
  }

  function setTimeRow(field: TimeField, index: number, column: "value" | "quantity", value: string) {
    setForm((current) => ({
      ...current,
      [field]: current[field].map((row, rowIndex) => rowIndex === index ? { ...row, [column]: value } : row),
    }));
  }

  function addTimeRow(field: TimeField) {
    setForm((current) => ({ ...current, [field]: [...current[field], makeTimeRow()] }));
  }

  function removeTimeRow(field: TimeField, index: number) {
    dirty.current=true;
    setForm((current) => ({
      ...current,
      [field]: current[field].length === 1
        ? [{ ...current[field][0], value: "", quantity: "1" }]
        : current[field].filter((_, rowIndex) => rowIndex !== index),
    }));
  }
}

type ModeDraft = { name: string; ttf: TimeRow[]; suspended: TimeRow[] };

function emptyModeDraft(): ModeDraft {
  return { name: "", ttf: [makeTimeRow()], suspended: [makeTimeRow()] };
}

function modeToDraft(mode: FailureMode): ModeDraft {
  return { name: mode.name, ttf: rowsFromValues(mode.ttf, true), suspended: rowsFromValues(mode.suspended, true) };
}

function modelUsesFailureModes(modelType: string) {
  return modelType === "failure_modes" || modelType === "repairable_failure_modes";
}

type TimeField = "ttf" | "suspended" | "repair_times";
type TimeRow = { id: number; value: string; quantity: string };

let nextTimeRowId = 0;

function makeTimeRow(value = "", quantity = 1): TimeRow {
  nextTimeRowId += 1;
  return { id: nextTimeRowId, value, quantity: String(quantity) };
}

function rowsFromValues(values: number[], groupRepeated = false): TimeRow[] {
  if (!values.length) return [makeTimeRow()];
  if (!groupRepeated) return values.map((value) => makeTimeRow(String(value)));

  const rows: TimeRow[] = [];
  for (const value of values) {
    const previous = rows[rows.length - 1];
    if (previous && Number(previous.value) === value && Number(previous.quantity) < 10000) {
      previous.quantity = String(Number(previous.quantity) + 1);
    } else {
      rows.push(makeTimeRow(String(value)));
    }
  }
  return rows;
}

type TimeSheetProps = {
  label: string;
  rows: TimeRow[];
  disabled: boolean;
  showQuantity?: boolean;
  onChange: (index: number, field: "value" | "quantity", value: string) => void;
  onAdd: () => void;
  onRemove: (index: number) => void;
};

function TimeSheet({ label, rows, disabled, showQuantity = false, onChange, onAdd, onRemove }: TimeSheetProps) {
  const gridRef = useRef<HTMLDivElement>(null);

  function handleAdd() {
    onAdd();
    window.requestAnimationFrame(() => {
      const inputs = gridRef.current?.querySelectorAll<HTMLInputElement>(".time-sheet-time");
      inputs?.[inputs.length - 1]?.focus();
    });
  }

  return (
    <div className="time-sheet">
      <div className="time-sheet-title">
        <span>{label}</span>
        <button type="button" className="time-sheet-add" onClick={handleAdd} disabled={disabled} aria-label={`Adicionar linha em ${label}`}>
          <Plus size={15} aria-hidden="true" /> Adicionar
        </button>
      </div>
      <div className={`time-sheet-grid${showQuantity ? " time-sheet-with-quantity" : ""}`} ref={gridRef} role="group" aria-label={label}>
        <div className="time-sheet-head" aria-hidden="true">
          <span>ID</span><span>Tempo (h)</span>{showQuantity && <span>Qtd.</span>}<span />
        </div>
        {rows.map((row, index) => (
          <div className="time-sheet-row" key={row.id}>
            <span className="time-sheet-id">{String(index + 1).padStart(2, "0")}</span>
            <input
              className="time-sheet-time"
              type="text"
              inputMode="decimal"
              value={row.value}
              onChange={(event) => onChange(index, "value", event.target.value)}
              aria-label={`${label}, linha ${index + 1}, tempo em horas`}
              placeholder="0"
              disabled={disabled}
            />
            {showQuantity && (
              <input
                className="time-sheet-quantity"
                type="number"
                min="1"
                max="10000"
                step="1"
                value={row.quantity}
                onChange={(event) => onChange(index, "quantity", event.target.value)}
                aria-label={`${label}, linha ${index + 1}, quantidade`}
                disabled={disabled}
              />
            )}
            <button type="button" className="time-sheet-remove" onClick={() => onRemove(index)} disabled={disabled} aria-label={`Remover linha ${index + 1} de ${label}`} title="Remover linha">
              <Trash2 size={14} aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

type BlockForm = {
  name: string;
  model_type: string;
  format: string;
  scenario: NonNullable<Block["crow_scenario"]>;
  termination: string;
  observationEnd: string;
  ttf: TimeRow[];
  suspended: TimeRow[];
  repair_times: TimeRow[];
  repair_policy: string;
  repair_effectiveness_q: string;
  feasibility: string;
  r_max: string;
  custo_pmm: string;
  corrective_cost: string;
  codigo_bom: string;
};

function blockToForm(block: Block): BlockForm {
  return {
    name: block.name,
    model_type: block.model_type,
    format: "tbf",
    scenario: block.crow_scenario ?? "operational",
    termination: block.observation_end == null ? "failure" : "time",
    observationEnd: String(block.observation_end ?? ""),
    ttf: rowsFromValues(block.ttf, true),
    suspended: rowsFromValues(block.suspended, true),
    repair_times: rowsFromValues(block.repair_times),
    repair_policy: block.repair_policy,
    repair_effectiveness_q: String(block.repair_effectiveness_q ?? 0),
    feasibility: String(block.feasibility),
    r_max: String(block.r_max),
    custo_pmm: block.custo_pmm == null ? "" : String(block.custo_pmm),
    corrective_cost: block.corrective_cost == null ? "" : String(block.corrective_cost),
    codigo_bom: block.codigo_bom || "",
  };
}

function formToPayload(form: BlockForm): BlockUpdatePayload {
  const repairable = form.model_type === "repairable_crow";
  const hasRepairProcess = modelHasRepairProcess(form.model_type);
  const repairTimes = hasRepairProcess
    ? parseTimeRows(form.repair_times, form.model_type === "replaceable" ? "Tempos de troca" : "Tempos de reparo")
    : [];
  const ttf = intervals(parseTimeRows(form.ttf, "TTF/TBF", true), repairable && form.format==="tte");
  const end = repairable && form.termination==="time" ? parseRequiredNumber(form.observationEnd.trim(), "Exposição total") : null;
  if(end!==null && (end<=0 || end*(1+1e-12)<ttf.reduce((s,t)=>s+t,0)))
    throw new Error("A exposição deve ser positiva e alcançar a última falha.");
  const name = form.name.trim();
  if (!name) throw new Error("Nome do bloco e obrigatorio.");
  if (name.includes("/")) throw new Error("Nome do bloco nao pode conter '/'.");
  return {
    name,
    model_type: form.model_type as BlockModelType,
    failure_process: expectedFailureProcess(form.model_type),
    repair_process: expectedRepairProcess(form.model_type, repairable, repairTimes),
    repairable,
    ttf, observation_end: end,
    crow_scenario: repairable ? form.scenario : "operational",
    suspended: form.model_type === "repairable_crow" ? [] : parseTimeRows(form.suspended, "Suspensões", true),
    repair_times: repairTimes,
    repair_policy: hasRepairProcess ? form.repair_policy : "perfect_repair",
    repair_effectiveness_q: hasRepairProcess ? parseRequiredNumber(form.repair_effectiveness_q, "Efetividade q") : 0,
    feasibility: parseRequiredNumber(form.feasibility, "Feasibility"),
    r_max: parseRequiredNumber(form.r_max, "R max"),
    custo_pmm: form.custo_pmm.trim() ? parseRequiredNumber(form.custo_pmm, "Custo PMM") : null,
    corrective_cost: form.corrective_cost.trim() ? parseRequiredNumber(form.corrective_cost, "Custo corretivo") : null,
    codigo_bom: form.codigo_bom.trim() || null,
  };
}

function expectedFailureProcess(modelType: string) {
  if (modelType === "repairable_crow") return "crow_amsaa";
  if (modelType === "failure_modes" || modelType === "repairable_failure_modes") return "competing_modes";
  return "fitted_lifetime";
}

function modelHasRepairProcess(modelType: string) {
  return modelType === "replaceable" || modelType === "repairable_crow" || modelType === "repairable_failure_modes";
}

function expectedRepairProcess(modelType: string, repairable: boolean, repairTimes: number[]) {
  if ((modelType === "non_repairable" || modelType === "failure_modes") && !repairable) return "none";
  if (modelType === "replaceable" || modelType === "repairable_crow" || modelType === "repairable_failure_modes" || repairable) {
    if (repairTimes.length >= 2) return "fitted_ttr";
    if (repairTimes.length === 1) return "fixed_mttr";
    return repairable ? "unknown" : "fallback_1h";
  }
  return "none";
}

function parseTimeRows(rows: TimeRow[], label: string, useQuantity = false): number[] {
  const values: number[] = [];
  for (const [index, row] of rows.entries()) {
    const value = row.value.trim();
    const quantity = row.quantity.trim();
    if (!value && (!useQuantity || quantity === "1")) continue;
    if (!value) {
      throw new Error(`${label}: informe o tempo da linha ${index + 1}.`);
    }
    const parsed = Number(value.replace(",", "."));
    if (!Number.isFinite(parsed) || parsed <= 0) {
      throw new Error(`${label}: a linha ${index + 1} deve ter um tempo maior que zero.`);
    }
    const count = useQuantity ? Number(quantity) : 1;
    if (!Number.isSafeInteger(count) || count < 1 || count > 10000) {
      throw new Error(`${label}: a quantidade da linha ${index + 1} deve ser um inteiro de 1 a 10.000.`);
    }
    if (values.length + count > 100000) {
      throw new Error(`${label}: o total não pode ultrapassar 100.000 itens.`);
    }
    for (let occurrence = 0; occurrence < count; occurrence += 1) values.push(parsed);
  }
  return values;
}

function parseRequiredNumber(value: string, label: string) {
  const parsed = Number(value.replace(",", "."));
  if (!Number.isFinite(parsed)) {
    throw new Error(`${label} deve ser numerico.`);
  }
  return parsed;
}
