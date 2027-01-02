import type { BlockCreatePayload, Gate } from "../types/api";
export type EquipmentTemplate = {
  id: string;
  label: string;
  description?: string;
  systemPrefix: string;
  rootGate: GateSpec;
  gates: GateSpec[];
  blocks: Array<BlockCreatePayload & { gate: string; position?: number; modes?: Array<{name:string; ttf:number[]; suspended:number[]}> }>;
  gateLinks: Array<{ gate: string; target: string; position?: number }>;
};

type GateSpec = {
  name: string;
  type: Gate["type"];
  k?: number;
};

// ReliaSoft, Development Test Data. The API stores operating intervals.
const epochs = [2.7,10.3,12.5,30.6,57,61.3,80,109.5,125,128.6,143.8,167.9,
  229.2,296.7,320.6,328.2,366.2,396.7,421.1,438.2,501.2,620];
const train = "MR_01";
export const equipmentTemplates: EquipmentTemplate[] = [
  {
    id: "gear-drive-crow",
    label: "Motoredutor · NHPP",
    description: "Motor com 22 eventos da ReliaSoft e redutor com dados simulados. Experimente uma missão de 24 h.",
    systemPrefix: "DEMO_MOTOREDUTOR",
    rootGate: { name: train, type: "series" },
    gates: [],
    gateLinks: [],
    blocks: [
      {
        ...block("M01_MOTOR", train, epochs.map((t,i)=>Number((t-(epochs[i-1]??0)).toFixed(1))), 0),
        model_type: "repairable_crow", repairable: true, repair_policy: "minimal_repair",
        repair_effectiveness_q: 1,
      },
      // Synthetic failure histories for the mechanical components.
      block("R01_ENTRADA_LA", train, [540,1220,1930,2460,3180,3790,4470,5610,6070,7400,9850,13400], 1),
      block("R02_ENTRADA_LOA", train, [1210,2530,3690,4300,5260,6120,6860,7820,8880,9850,11600,14520], 2),
      {
        ...block("G01_PINHAO", train, [], 3), model_type: "failure_modes",
        modes: [
          {name:"Pitting nos flancos", ttf:[980,2430,3510,4120,6020,7830,9750,12310], suspended:[]},
          {name:"Fratura na raiz do dente", ttf:[460,1610,3280,5290,6370,8290,11240,15140], suspended:[]},
        ],
      },
      {
        ...block("G02_COROA", train, [], 4), model_type: "failure_modes",
        modes: [
          {name:"Desgaste abrasivo", ttf:[1840,3210,5540,6870,8210,9620,11380,15210], suspended:[]},
          {name:"Fadiga de contato", ttf:[2530,4110,6260,7130,8950,10480,13450,17720], suspended:[]},
        ],
      },
      block("R03_SAIDA_LA", train, [710,1540,2380,3560,4420,5620,6450,7540,8700,9880,11570,14300], 5),
      block("R04_SAIDA_LOA", train, [1600,2920,4160,5480,6310,7290,8420,9780,10820,12180,14360,16600], 6),
    ],
  },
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
    description: "Cria nove blocos com ligações em série e em paralelo no editor livre. Informe TTFs reais para calcular R(t).",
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
