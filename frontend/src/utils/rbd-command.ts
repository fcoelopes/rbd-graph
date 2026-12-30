import type { BlockModelType, Gate } from "../types/api";

export type RbdCommand =
  | { kind: "help" | "clear" | "list" | "system-list" }
  | { kind: "system-create"; name: string }
  | { kind: "system-connect"; child: string; system: string; gate: string }
  | { kind: "system-topology"; system: string; raw: boolean }
  | { kind: "block-list" | "gate-list"; system: string }
  | { kind: "mode-list"; system: string; block: string }
  | { kind: "mode-append"; system: string; block: string; name: string; ttf: number[] }
  | { kind: "block-append-ttf"; system: string; block: string; ttf: number[] }
  | { kind: "block-append-suspended"; system: string; block: string; suspended: number[] }
  | { kind: "block-update-observations"; system: string; block: string; ttf?: number[]; suspended?: number[] }
  | { kind: "calc"; time: number; system?: string; bx?: number }
  | { kind: "summary"; system: string; time: number }
  | { kind: "gate"; name: string; gateType: Gate["type"]; k: number; after?: string; system?: string; cliSyntax?: boolean }
  | { kind: "gate-connect"; system: string; source: string; target: string; targetType: "gate" | "system" }
  | { kind: "gate-root"; system: string; gate: string }
  | { kind: "block"; name: string; gate?: string; model: BlockModelType; ttf: number[]; suspended: number[]; repairTimes: number[]; system?: string; cliSyntax?: boolean; repairable?: boolean; failureProcess?: string; repairProcess?: string; repairPolicy?: string; q?: number; feasibility?: number; rMax?: number; custoPmm?: number; codigoBom?: string }
  | { kind: "mode"; block: string; name: string; ttf: number[]; suspended: number[]; system?: string; cliSyntax?: boolean }
  | { kind: "connect"; source: string; target: string; system?: string };

export const commandHelp = [
  "Sintaxe da CLI rbd (o RBD aberto é o sistema padrão; -s pode ser usado):",
  '  rbd system create "SYS_TESTE"',
  "  rbd system list",
  "  rbd gate add G_ROOT --type series",
  "  rbd gate root G_ROOT",
  "  rbd gate connect G_CHILD -s SYS_TESTE --to G_ROOT --target-type gate",
  "  rbd block add Motor --ttf 400,800",
  "  rbd block append-ttf Motor --ttf 400x3,800  (acrescenta TTF)",
  "  rbd block append-suspended Motor --suspended 1000x3  (acrescenta suspensões)",
  "  rbd block update Motor --ttf 400,800 --suspended 1000  (substitui as listas informadas)",
  "  rbd block connect Motor -s SYS_TESTE --gate G_ROOT",
  '  rbd block mode-add Motor -s SYS_TESTE --name "Falha elétrica" --ttf 400,800',
  "  rbd calc --t 1000 --bx 10",
  "  rbd summary SYS_TESTE --t 1000",
  "  rbd system topology SYS_TESTE  |  rbd block list -s SYS_TESTE  |  rbd gate list -s SYS_TESTE",
  "  rbd block mode-append Motor -s SYS_TESTE --name Falha --ttf 1200",
  "Também aceito atalhos anteriores: gate add, block add, mode add, connect, calc, list.",
  "TTF/TBF, suspensões e reparos aceitam quantidade com x (ex.: 400x3). Use ponto decimal.",
].join("\n");

function words(input: string): string[] {
  const result: string[] = [];
  let current = "";
  let quote: "'" | '"' | null = null;
  let escaped = false;
  for (const char of input) {
    if (escaped) {
      current += char;
      escaped = false;
    } else if (quote && char === "\\") {
      escaped = true;
    } else if (quote && char === quote) {
      quote = null;
    } else if (!quote && (char === '"' || char === "'")) {
      quote = char;
    } else if (!quote && /\s/.test(char)) {
      if (current) result.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  if (quote || escaped) throw new Error("Aspas não fechadas no comando.");
  if (current) result.push(current);
  return result;
}

function options(args: string[], allowed: string[]) {
  const result: Record<string, string> = {};
  for (const arg of args) {
    const equal = arg.indexOf("=");
    if (equal < 1) throw new Error(`Opção inválida: ${arg}. Use chave=valor.`);
    const key = arg.slice(0, equal).toLowerCase();
    if (!allowed.includes(key)) throw new Error(`Opção desconhecida: ${key}.`);
    if (key in result) throw new Error(`Opção repetida: ${key}.`);
    result[key] = arg.slice(equal + 1);
    if (!result[key]) throw new Error(`Informe um valor para ${key}.`);
  }
  return result;
}

export function observationTimes(value: string | undefined, label: string): number[] {
  if (!value) return [];
  const times: number[] = [];
  for (const item of value.split(",")) {
    const match = /^(\d+(?:\.\d+)?)(?:[x*](\d+))?$/i.exec(item.trim());
    if (!match) throw new Error(`${label}: use tempos positivos separados por vírgula (ex.: 400x3,850).`);
    const time = Number(match[1]);
    const count = match[2] ? Number(match[2]) : 1;
    if (!Number.isFinite(time) || time <= 0 || !Number.isSafeInteger(count) || count < 1 || count > 10000 || times.length + count > 10000) {
      throw new Error(`${label}: tempo ou quantidade inválida (máximo 10000 observações).`);
    }
    for (let index = 0; index < count; index += 1) times.push(time);
  }
  return times;
}

export function parseRbdCommand(input: string, currentSystem?: string): RbdCommand {
  const tokens = words(input.trim());
  if (tokens[0] === "rbd") return parseCliSyntax(tokens.slice(1), currentSystem);
  const [verb, ...args] = tokens;
  if (!verb) throw new Error("Digite um comando ou help para ver exemplos.");
  if (["help", "ajuda", "?", "clear", "limpar", "list", "listar"].includes(verb)) {
    if (args.length) throw new Error("Este comando não aceita argumentos.");
    if (["help", "ajuda", "?"].includes(verb)) return { kind: "help" };
    if (["clear", "limpar"].includes(verb)) return { kind: "clear" };
    return { kind: "list" };
  }
  if (["calc", "calcular"].includes(verb)) {
    if (args.length !== 1 || !Number.isFinite(Number(args[0])) || Number(args[0]) <= 0) throw new Error("Uso: calc <tempo positivo em horas>.");
    return { kind: "calc", time: Number(args[0]) };
  }
  if (["connect", "ligar"].includes(verb)) {
    if (args.length !== 2 || args[0] === args[1]) throw new Error("Uso: connect <bloco|gate origem> <gate destino>.");
    return { kind: "connect", source: args[0], target: args[1] };
  }
  if (["gate", "porta"].includes(verb)) {
    if (args[0] !== "add" || args.length < 3) throw new Error("Uso: gate add <nome> <series|parallel|koon> [k=2] [after=gate].");
    const gateType = args[2] as Gate["type"];
    if (!["series", "parallel", "koon"].includes(gateType)) throw new Error("Tipo de gate: series, parallel ou koon.");
    const opts = options(args.slice(3), ["k", "after"]);
    if (opts.after === args[1]) throw new Error("Um gate não pode ser inserido após ele mesmo.");
    const k = opts.k ? Number(opts.k) : gateType === "koon" ? 2 : 1;
    if (!Number.isSafeInteger(k) || k < 1 || (gateType !== "koon" && k !== 1)) throw new Error("k deve ser inteiro positivo; use k apenas com koon.");
    return { kind: "gate", name: args[1], gateType, k, after: opts.after };
  }
  if (["block", "bloco"].includes(verb)) {
    if (args[0] !== "add" || args.length < 2) throw new Error("Uso: block add <nome> [gate=gate] [model=modelo] [ttf=...] [suspended=...] [ttr=...].");
    const opts = options(args.slice(2), ["gate", "model", "ttf", "suspended", "ttr"]);
    const model = (opts.model ?? "non_repairable") as BlockModelType;
    if (!["non_repairable", "replaceable", "failure_modes", "repairable_crow", "repairable_failure_modes"].includes(model)) throw new Error(`Modelo desconhecido: ${model}.`);
    const ttf = observationTimes(opts.ttf, model === "repairable_crow" ? "TBF" : "TTF");
    const suspended = observationTimes(opts.suspended, "Suspensões");
    const repairTimes = observationTimes(opts.ttr, "TTR");
    if (["non_repairable", "replaceable", "repairable_crow"].includes(model) && ttf.length < 2) throw new Error("Informe ao menos dois TTF/TBF para este modelo.");
    if (["failure_modes", "repairable_failure_modes"].includes(model) && ttf.length) throw new Error("Para modelos por modo, use mode add para informar TTFs por modo.");
    if (["non_repairable", "failure_modes"].includes(model) && repairTimes.length) throw new Error("Este modelo não usa TTR.");
    if (model === "repairable_crow" && repairTimes.length < 2) throw new Error("Reparável Crow-AMSAA exige ao menos dois tempos de reparo em ttr=.");
    if (["failure_modes", "repairable_failure_modes"].includes(model) && suspended.length) throw new Error("Informe suspensões por modo com mode add.");
    return { kind: "block", name: args[1], gate: opts.gate, model, ttf, suspended, repairTimes };
  }
  if (["mode", "modo"].includes(verb)) {
    if (args[0] !== "add" || args.length < 4) throw new Error('Uso: mode add <bloco> "<nome do modo>" ttf=... [suspended=...].');
    const opts = options(args.slice(3), ["ttf", "suspended"]);
    const ttf = observationTimes(opts.ttf, "TTF");
    if (!ttf.length) throw new Error("Informe ao menos um TTF para o modo.");
    return { kind: "mode", block: args[1], name: args[2], ttf, suspended: observationTimes(opts.suspended, "Suspensões") };
  }
  throw new Error(`Comando desconhecido: ${verb}. Digite help.`);
}

type CliOptionSpec = Record<string, { key: string; flag?: boolean }>;

function cliOptions(args: string[], spec: CliOptionSpec, usage: string) {
  const positionals: string[] = [];
  const options: Record<string, string | boolean> = {};
  for (let index = 0; index < args.length; index += 1) {
    const token = args[index];
    if (!token.startsWith("-")) {
      positionals.push(token);
      continue;
    }
    const equal = token.indexOf("=");
    const spelling = equal < 0 ? token : token.slice(0, equal);
    const definition = spec[spelling];
    if (!definition) throw new Error("Opção desconhecida: " + spelling + ". Uso: " + usage);
    if (definition.key in options) throw new Error("Opção repetida: " + spelling + ".");
    if (definition.flag) {
      if (equal >= 0) throw new Error(spelling + " não recebe valor.");
      options[definition.key] = true;
    } else {
      const value = equal >= 0 ? token.slice(equal + 1) : args[++index];
      if (!value || (equal < 0 && value.startsWith("-"))) throw new Error("Informe um valor para " + spelling + ".");
      options[definition.key] = value;
    }
  }
  return { positionals, options };
}

function requiredCliValue(options: Record<string, string | boolean>, key: string, usage: string, fallback?: string): string {
  const value = options[key] ?? fallback;
  if (typeof value !== "string" || !value.trim()) throw new Error("Uso: " + usage);
  return value;
}

function cliNumber(value: string | boolean | undefined, name: string, lower: number, upper = Infinity): number {
  const number = Number(value);
  if (typeof value !== "string" || !Number.isFinite(number) || number < lower || number > upper) {
    throw new Error(name + " deve estar entre " + lower + " e " + (Number.isFinite(upper) ? upper : "infinito") + ".");
  }
  return number;
}

function cliSystemOption(): CliOptionSpec {
  return { "--system": { key: "system" }, "-s": { key: "system" } };
}

function parseCliSyntax(tokens: string[], currentSystem?: string): RbdCommand {
  const [group, action, ...rest] = tokens;
  const resolveOpenSystem = (requested: string) =>
    currentSystem && requested.toLocaleLowerCase("pt-BR") === currentSystem.toLocaleLowerCase("pt-BR")
      ? currentSystem : requested;
  const requiredSystem = (options: Record<string, string | boolean>, usage: string) =>
    resolveOpenSystem(requiredCliValue(options, "system", usage, currentSystem));
  if (!group || group === "--help" || group === "-h") return { kind: "help" };
  if (group === "system") {
    if (action === "create") {
      if (rest.length !== 1 || !rest[0].trim()) throw new Error('Uso: rbd system create "NOME".');
      return { kind: "system-create", name: rest[0] };
    }
    if (action === "list" && rest.length === 0) return { kind: "system-list" };
    if (action === "connect") {
      const usage = "rbd system connect FILHO -s SISTEMA --gate GATE";
      const { positionals, options } = cliOptions(rest, { ...cliSystemOption(), "--gate": { key: "gate" }, "-g": { key: "gate" } }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      return { kind: "system-connect", child: positionals[0], system: requiredSystem(options, usage), gate: requiredCliValue(options, "gate", usage) };
    }
    if (action === "topology") {
      const { positionals, options } = cliOptions(rest, { "--raw": { key: "raw", flag: true } }, "rbd system topology SISTEMA [--raw]");
      if (positionals.length > 1 || (!positionals.length && !currentSystem)) throw new Error("Uso: rbd system topology [SISTEMA] [--raw].");
      return { kind: "system-topology", system: resolveOpenSystem(positionals[0] ?? currentSystem!), raw: options.raw === true };
    }
  }
  if (group === "gate") {
    if (action === "add") {
      const usage = "rbd gate add NOME -s SISTEMA --type series|parallel|koon [--k N]";
      const { positionals, options } = cliOptions(rest, {
        ...cliSystemOption(), "--type": { key: "type" }, "-t": { key: "type" }, "--k": { key: "k" },
      }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      const type = requiredCliValue(options, "type", usage) as Gate["type"];
      if (!["series", "parallel", "koon"].includes(type)) throw new Error("--type deve ser series, parallel ou koon.");
      const k = options.k === undefined ? 1 : cliNumber(options.k, "--k", 1);
      if (!Number.isSafeInteger(k) || (type !== "koon" && k !== 1)) throw new Error("--k deve ser inteiro positivo e só se aplica a koon.");
      return { kind: "gate", name: positionals[0], system: requiredSystem(options, usage), gateType: type, k, cliSyntax: true };
    }
    if (action === "connect") {
      const usage = "rbd gate connect GATE -s SISTEMA --to DESTINO [--target-type gate|system]";
      const { positionals, options } = cliOptions(rest, {
        ...cliSystemOption(), "--to": { key: "to" }, "--target-type": { key: "targetType" }, "-T": { key: "targetType" },
      }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      const targetType = (options.targetType ?? "gate") as string;
      if (!["gate", "system"].includes(targetType)) throw new Error("--target-type deve ser gate ou system.");
      return { kind: "gate-connect", source: positionals[0], system: requiredSystem(options, usage), target: requiredCliValue(options, "to", usage), targetType: targetType as "gate" | "system" };
    }
    if (action === "root") {
      const usage = "rbd gate root GATE -s SISTEMA";
      const { positionals, options } = cliOptions(rest, cliSystemOption(), usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      return { kind: "gate-root", gate: positionals[0], system: requiredSystem(options, usage) };
    }
    if (action === "list") {
      const usage = "rbd gate list -s SISTEMA";
      const { positionals, options } = cliOptions(rest, cliSystemOption(), usage);
      if (positionals.length) throw new Error("Uso: " + usage);
      return { kind: "gate-list", system: requiredSystem(options, usage) };
    }
  }
  if (group === "block") {
    if (action === "add") {
      const usage = "rbd block add NOME -s SISTEMA [--model MODELO] [--ttf TEMPOS] [--suspended TEMPOS]";
      const { positionals, options } = cliOptions(rest, {
        ...cliSystemOption(),
        "--model": { key: "model" }, "--ttf": { key: "ttf" }, "-t": { key: "ttf" },
        "--tbf": { key: "tbf" }, "--suspended": { key: "suspended" },
        "--repair-times": { key: "repairTimes" }, "--ttr": { key: "ttr" },
        "--repairable": { key: "repairable", flag: true }, "--non-repairable": { key: "nonRepairable", flag: true },
        "--failure-process": { key: "failureProcess" }, "--repair-process": { key: "repairProcess" },
        "--repair-policy": { key: "repairPolicy" }, "--repair-effectiveness-q": { key: "q" },
        "--feasibility": { key: "feasibility" }, "-f": { key: "feasibility" },
        "--r-max": { key: "rMax" }, "--custo-pmm": { key: "custoPmm" }, "--codigo-bom": { key: "codigoBom" },
      }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      if (options.ttf !== undefined && options.tbf !== undefined) throw new Error("Use --ttf ou --tbf, não ambos.");
      if (options.repairTimes !== undefined && options.ttr !== undefined) throw new Error("Use --repair-times ou --ttr, não ambos.");
      if (options.repairable && options.nonRepairable) throw new Error("Use --repairable ou --non-repairable.");
      const repairTimes = observationTimes((options.repairTimes ?? options.ttr) as string | undefined, "TTR");
      const repairable = options.repairable === true || options.model === "repairable_crow";
      const model = (options.model ?? (repairable ? "repairable_crow" : repairTimes.length ? "replaceable" : "non_repairable")) as BlockModelType;
      if (!["non_repairable", "replaceable", "failure_modes", "repairable_crow", "repairable_failure_modes"].includes(model)) throw new Error("Modelo desconhecido: " + model + ".");
      const ttf = observationTimes((options.ttf ?? options.tbf) as string | undefined, repairable ? "TBF" : "TTF");
      const suspended = observationTimes(options.suspended as string | undefined, "Suspensões");
      if (ttf.length === 1) throw new Error("Mínimo de dois TTF/TBF para ajuste.");
      if (repairable && suspended.length) throw new Error("Bloco reparável não aceita --suspended.");
      if (repairable && repairTimes.length < 2) throw new Error("Bloco reparável exige ao menos dois --repair-times.");
      if (model === "non_repairable" && repairTimes.length) throw new Error("--model non_repairable não aceita --repair-times.");
      return {
        kind: "block", name: positionals[0], system: requiredSystem(options, usage),
        model, ttf, suspended, repairTimes, repairable, cliSyntax: true,
        failureProcess: options.failureProcess as string | undefined,
        repairProcess: options.repairProcess as string | undefined,
        repairPolicy: options.repairPolicy as string | undefined,
        q: options.q === undefined ? undefined : cliNumber(options.q, "--repair-effectiveness-q", 0, 1),
        feasibility: options.feasibility === undefined ? undefined : cliNumber(options.feasibility, "--feasibility", 0, 0.999999),
        rMax: options.rMax === undefined ? undefined : cliNumber(options.rMax, "--r-max", 0.00000001, 1),
        custoPmm: options.custoPmm === undefined ? undefined : cliNumber(options.custoPmm, "--custo-pmm", 0),
        codigoBom: options.codigoBom as string | undefined,
      };
    }
    if (action === "append-ttf" || action === "append-suspended" || action === "update") {
      const usage = action === "append-ttf"
        ? "rbd block append-ttf BLOCO [-s SISTEMA] --ttf TEMPOS"
        : action === "append-suspended"
          ? "rbd block append-suspended BLOCO [-s SISTEMA] --suspended TEMPOS"
          : "rbd block update BLOCO [-s SISTEMA] [--ttf TEMPOS] [--suspended TEMPOS]";
      const { positionals, options } = cliOptions(rest, {
        ...cliSystemOption(),
        ...(action !== "append-suspended" ? { "--ttf": { key: "ttf" }, "-t": { key: "ttf" } } : {}),
        ...(action === "update" ? { "--tbf": { key: "tbf" } } : {}),
        ...(action !== "append-ttf" ? { "--suspended": { key: "suspended" } } : {}),
      }, usage);
      if (positionals.length !== 1 || (options.ttf !== undefined && options.tbf !== undefined)) throw new Error("Uso: " + usage);
      const system = requiredSystem(options, usage);
      const block = positionals[0];
      if (action === "append-ttf") {
        return { kind: "block-append-ttf", system, block,
          ttf: observationTimes(requiredCliValue(options, "ttf", usage), "TTF/TBF") };
      }
      if (action === "append-suspended") {
        return { kind: "block-append-suspended", system, block,
          suspended: observationTimes(requiredCliValue(options, "suspended", usage), "Suspensões") };
      }
      if (options.ttf === undefined && options.tbf === undefined && options.suspended === undefined) throw new Error("Uso: " + usage);
      const ttf = options.ttf !== undefined || options.tbf !== undefined
        ? observationTimes((options.ttf ?? options.tbf) as string, "TTF/TBF") : undefined;
      const suspended = options.suspended !== undefined
        ? observationTimes(options.suspended as string, "Suspensões") : undefined;
      if (ttf && ttf.length < 2) throw new Error("Informe ao menos dois TTF/TBF para substituir os tempos.");
      return { kind: "block-update-observations", system, block, ttf, suspended };
    }
    if (action === "connect") {
      const usage = "rbd block connect BLOCO -s SISTEMA --gate GATE";
      const { positionals, options } = cliOptions(rest, { ...cliSystemOption(), "--gate": { key: "gate" }, "-g": { key: "gate" } }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      return { kind: "connect", source: positionals[0], target: requiredCliValue(options, "gate", usage), system: requiredSystem(options, usage) };
    }
    if (action === "list") {
      const usage = "rbd block list -s SISTEMA";
      const { positionals, options } = cliOptions(rest, cliSystemOption(), usage);
      if (positionals.length) throw new Error("Uso: " + usage);
      return { kind: "block-list", system: requiredSystem(options, usage) };
    }
    if (["mode-add", "mode-append", "mode-list"].includes(action)) {
      const usage = "rbd block " + action + " BLOCO -s SISTEMA" + (action === "mode-list" ? "" : " --name MODO --ttf TEMPOS");
      const { positionals, options } = cliOptions(rest, {
        ...cliSystemOption(), "--name": { key: "name" }, "-n": { key: "name" },
        "--ttf": { key: "ttf" }, "-t": { key: "ttf" }, "--suspended": { key: "suspended" },
      }, usage);
      if (positionals.length !== 1) throw new Error("Uso: " + usage);
      const system = requiredSystem(options, usage);
      if (action === "mode-list") {
        if (options.name || options.ttf || options.suspended) throw new Error("Uso: " + usage);
        return { kind: "mode-list", system, block: positionals[0] };
      }
      const name = requiredCliValue(options, "name", usage);
      const ttf = observationTimes(requiredCliValue(options, "ttf", usage), "TTF");
      if (!ttf.length) throw new Error("Informe ao menos um TTF.");
      if (action === "mode-append") {
        if (options.suspended) throw new Error("mode-append não aceita --suspended.");
        return { kind: "mode-append", system, block: positionals[0], name, ttf };
      }
      return { kind: "mode", system, block: positionals[0], name, ttf, suspended: observationTimes(options.suspended as string | undefined, "Suspensões"), cliSyntax: true };
    }
  }
  if (group === "calc" || (group === "analyze" && action === "calc")) {
    const args = group === "calc" ? tokens.slice(1) : rest;
    const usage = "rbd calc [SISTEMA] --t HORAS [--bx PERCENTIL]";
    const { positionals, options } = cliOptions(args, { "--t": { key: "t" }, "--bx": { key: "bx" } }, usage);
    if (positionals.length > 1 || (!positionals.length && !currentSystem)) throw new Error("Uso: " + usage);
    return {
      kind: "calc", system: resolveOpenSystem(positionals[0] ?? currentSystem!), time: cliNumber(requiredCliValue(options, "t", usage), "--t", 0.00000001),
      bx: options.bx === undefined ? 10 : cliNumber(options.bx, "--bx", 0.00000001, 99.999999),
    };
  }
  if (group === "summary" || (group === "analyze" && action === "summary")) {
    const args = group === "summary" ? tokens.slice(1) : rest;
    const usage = "rbd summary [SISTEMA] --t HORAS";
    const { positionals, options } = cliOptions(args, { "--t": { key: "t" } }, usage);
    if (positionals.length > 1 || (!positionals.length && !currentSystem)) throw new Error("Uso: " + usage);
    return { kind: "summary", system: resolveOpenSystem(positionals[0] ?? currentSystem!), time: cliNumber(requiredCliValue(options, "t", usage), "--t", 0.00000001) };
  }
  if (action === "--help" || action === "-h") return { kind: "help" };
  throw new Error("Comando rbd não disponível no editor: " + tokens.join(" ") + ". Digite help.");
}
