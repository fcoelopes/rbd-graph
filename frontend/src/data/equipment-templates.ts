import type { BlockCreatePayload, Gate } from "../types/api";
export type EquipmentTemplate = {
  id: string;
  label: string;
  description?: string;
  systemPrefix: string;
  rootGate: GateSpec;
  gates: GateSpec[];
  blocks: Array<BlockCreatePayload & { gate: string; position?: number }>;
  gateLinks: Array<{ gate: string; target: string; position?: number }>;
};

type GateSpec = {
  name: string;
  type: Gate["type"];
  k?: number;
};

export const equipmentTemplates: EquipmentTemplate[] = [
  {
    id: "motor-pump",
    label: "Moto-bomba",
    systemPrefix: "TPL_MOTOBOMBA",
    rootGate: { name: "SISTEMA_MOTOBOMBA", type: "series" },
    gates: [
      { name: "ACIONAMENTO", type: "series" },
      { name: "TRANSMISSAO", type: "series" },
      { name: "BOMBA_CENTRIFUGA", type: "series" },
      { name: "VEDACAO_LUBRIFICACAO", type: "series" },
    ],
    gateLinks: [
      { gate: "ACIONAMENTO", target: "SISTEMA_MOTOBOMBA" },
      { gate: "TRANSMISSAO", target: "SISTEMA_MOTOBOMBA" },
      { gate: "BOMBA_CENTRIFUGA", target: "SISTEMA_MOTOBOMBA" },
      { gate: "VEDACAO_LUBRIFICACAO", target: "SISTEMA_MOTOBOMBA" },
    ],
    blocks: [
      block("MOTOR_ELETRICO", "ACIONAMENTO", [6200, 7100, 8300, 9400, 10100, 11800]),
      block("PAINEL_PARTIDA_INVERSOR", "ACIONAMENTO", [5400, 6900, 7600, 8800, 9700, 10900]),
      block("ACOPLAMENTO_ELASTICO", "TRANSMISSAO", [8200, 9100, 10400, 11900, 13100, 15000]),
      block("ALINHAMENTO_BASE", "TRANSMISSAO", [9300, 11200, 12800, 14000, 15800, 17100]),
      block("CARCACA_VOLUTA", "BOMBA_CENTRIFUGA", [18000, 21000, 24000, 27000, 31000, 35000]),
      block("ROTOR_IMPULSOR", "BOMBA_CENTRIFUGA", [7600, 8400, 9800, 11200, 12600, 14500]),
      block("MANCAIS_BOMBA", "BOMBA_CENTRIFUGA", [5200, 6100, 7200, 8400, 9600, 10800]),
      block("SELO_MECANICO", "VEDACAO_LUBRIFICACAO", [2600, 3100, 3700, 4500, 5200, 6100]),
      block("SISTEMA_LUBRIFICACAO", "VEDACAO_LUBRIFICACAO", [4800, 5700, 6800, 7900, 9300, 10600]),
    ],
  },
  {
    id: "compressor",
    label: "Compressor",
    systemPrefix: "TPL_COMPRESSOR",
    rootGate: { name: "SISTEMA_COMPRESSOR", type: "series" },
    gates: [
      { name: "ACIONAMENTO_COMPRESSOR", type: "series" },
      { name: "TREM_COMPRESSAO", type: "series" },
      { name: "VALVULAS_PROCESSO", type: "series" },
      { name: "AUXILIARES", type: "series" },
      { name: "PROTECOES_CONTROLE", type: "series" },
    ],
    gateLinks: [
      { gate: "ACIONAMENTO_COMPRESSOR", target: "SISTEMA_COMPRESSOR" },
      { gate: "TREM_COMPRESSAO", target: "SISTEMA_COMPRESSOR" },
      { gate: "VALVULAS_PROCESSO", target: "SISTEMA_COMPRESSOR" },
      { gate: "AUXILIARES", target: "SISTEMA_COMPRESSOR" },
      { gate: "PROTECOES_CONTROLE", target: "SISTEMA_COMPRESSOR" },
    ],
    blocks: [
      block("MOTOR_PRINCIPAL", "ACIONAMENTO_COMPRESSOR", [6800, 7900, 9100, 10300, 11600, 13200]),
      block("ACOPLAMENTO_REDUTOR", "ACIONAMENTO_COMPRESSOR", [7400, 8800, 9900, 11200, 13000, 14900]),
      block("CILINDRO_COMPRESSAO", "TREM_COMPRESSAO", [9000, 10500, 12400, 14100, 16000, 18300]),
      block("PISTAO_ANEIS", "TREM_COMPRESSAO", [4300, 5200, 6100, 7300, 8600, 9800]),
      block("MANCAIS_VIRABREQUIM", "TREM_COMPRESSAO", [6100, 7200, 8400, 9900, 11400, 13100]),
      block("VALVULA_SUCCAO", "VALVULAS_PROCESSO", [3500, 4200, 5100, 6200, 7400, 8600]),
      block("VALVULA_DESCARGA", "VALVULAS_PROCESSO", [3300, 4100, 4900, 5900, 7000, 8300]),
      block("SISTEMA_LUBRIFICACAO", "AUXILIARES", [4800, 5600, 6900, 8100, 9400, 11100]),
      block("SISTEMA_RESFRIAMENTO", "AUXILIARES", [5200, 6300, 7600, 8800, 10200, 11900]),
      block("PRESSOSTATOS_TRANSMISSORES", "PROTECOES_CONTROLE", [5800, 6800, 7900, 9300, 10800, 12400]),
      block("PAINEL_CONTROLE_INTERTRAVAS", "PROTECOES_CONTROLE", [6400, 7600, 9000, 10500, 12100, 14000]),
    ],
  },
  {
    id: "mixed-figure-2-2",
    label: "Sistema misto (Fig. 2.2)",
    description: "Cria os nove blocos e os sete gates da figura. Informe TTFs reais para calcular R(t).",
    systemPrefix: "TPL_SISTEMA_MISTO",
    // a · { [b · ((c · d) || e)] || [(g || h) · f] } · k
    rootGate: { name: "SERIE_SISTEMA", type: "series" },
    gates: [
      { name: "PAR_RAMOS", type: "parallel" },
      { name: "SER_RAMO_SUPERIOR", type: "series" },
      { name: "PAR_CD_E", type: "parallel" },
      { name: "SER_CD", type: "series" },
      { name: "SER_RAMO_INFERIOR", type: "series" },
      { name: "PAR_GH", type: "parallel" },
    ],
    gateLinks: [
      { gate: "PAR_RAMOS", target: "SERIE_SISTEMA", position: 1 },
      { gate: "SER_RAMO_SUPERIOR", target: "PAR_RAMOS", position: 0 },
      { gate: "SER_RAMO_INFERIOR", target: "PAR_RAMOS", position: 1 },
      { gate: "PAR_CD_E", target: "SER_RAMO_SUPERIOR", position: 1 },
      { gate: "SER_CD", target: "PAR_CD_E", position: 0 },
      { gate: "PAR_GH", target: "SER_RAMO_INFERIOR", position: 0 },
    ],
    // A figura fornece R(t), mas não informa o tempo t nem observações TTF.
    // Os blocos começam vazios para não apresentar um ajuste estatístico inventado.
    blocks: [
      block("a", "SERIE_SISTEMA", [], 0),
      block("b", "SER_RAMO_SUPERIOR", [], 0),
      block("c", "SER_CD", [], 0),
      block("d", "SER_CD", [], 1),
      block("e", "PAR_CD_E", [], 1),
      block("g", "PAR_GH", [], 0),
      block("h", "PAR_GH", [], 1),
      block("f", "SER_RAMO_INFERIOR", [], 1),
      block("k", "SERIE_SISTEMA", [], 2),
    ],
  },
];

function block(name: string, gate: string, ttf: number[], position?: number): BlockCreatePayload & { gate: string; position?: number } {
  return {
    name,
    gate,
    position,
    model_type: "non_repairable",
    ttf,
    suspended: [],
    repairable: false,
    repair_times: [],
    repair_policy: "perfect_repair",
    repair_effectiveness_q: 0,
    feasibility: 0.5,
    r_max: 1,
  };
}
