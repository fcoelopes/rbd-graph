# rbd-graph UI - Plano de Desenvolvimento Frontend
*Versao 1.1 - alinhado ao backend atual*

---

## 1. Visao Geral

Interface web para o rbd-graph que permite montar sistemas RBD visualmente via drag-and-drop, lancar dados de falha/reparo, calcular metricas e gerar relatorios sem depender da CLI.

**Usuario primario:** profissional de PCM com historico de ordens SAP PM, que precisa montar um RBD, calcular confiabilidade/disponibilidade e defender uma decisao de manutencao com numero na mao.

**Principio de design:** ferramenta de engenharia, nao dashboard executivo. Visual denso, informacao primeiro, pouca decoracao.

**Estado atual que guia este plano:**
- O backend FastAPI ja existe em `src/rbd/main.py`.
- A autenticacao ja existe no mesmo servico: `/auth/register`, `/auth/login`, `/auth/me`.
- O token atual e JWT Bearer via header `Authorization`.
- Usuarios sao persistidos em Postgres/Timescale via `db_auth.py`.
- Sistemas, blocos e gates sao persistidos em Neo4j.
- O frontend atual e um terminal HTTP estatico minimo em `frontend/`.

---

## 2. Arquitetura

### Arquitetura alvo v1

```
Docker Compose
├── frontend              ← React + Vite, build estatico
├── api                   ← FastAPI existente, porta 8000
│     ├── /auth           ← auth embutida existente
│     └── /systems        ← sistemas, blocos, gates, analises
├── neo4j                 ← grafo RBD
└── timescaledb           ← usuarios + snapshots historicos
```

### Deploy local

Na v1, manter o Compose simples:
- `api` exposto em `8000`.
- `frontend` exposto em `5174` ou servido por Vite em desenvolvimento.
- Sem `auth-api` separado.
- Sem `auth-db` separado enquanto `db_auth.py` usar `AUTH_DB_URL` ou `TSDB_URL`.

Nginx pode entrar depois como Fase 7 para producao. Ele nao e requisito para validar a UI.

### Autenticacao

Usar a auth existente:
- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`

O frontend guarda o `access_token` em memoria/Zustand e anexa `Authorization: Bearer <token>` nas chamadas. Para sobreviver a refresh de pagina na v1, pode persistir em `sessionStorage` com risco aceito em ambiente local/controlado.

**Upgrade futuro:** trocar para cookie httpOnly + refresh token. Isso exige mudanca coordenada no backend e deve ficar fora do MVP de UI.

### Multi-tenant por usuario

O plano antigo assumia `owner_id`, mas o backend ainda usa nomes globais de sistema. Antes de expor login como isolamento real, implementar:
- `owner_id` ou `owner_username` em `(:System)`.
- Constraint composta por usuario + nome do sistema.
- Filtro por usuario em `create_system`, `list_systems`, `system_exists`, `delete_system`, `load_graph` e todas as operacoes de blocos/gates.
- Middleware/dependencia que extrai o subject do JWT e passa o usuario para a camada `db`.
- Modo local/CLI com auth desabilitada ou owner padrao.

Sem isso, login e apenas identificacao, nao isolamento.

### Persistencia do canvas

React Flow precisa persistir dados que hoje o backend nao guarda:
- posicao dos nodes (`x`, `y`);
- viewport (`zoom`, `x`, `y`);
- IDs estaveis dos nodes/edges de UI;
- mapeamento entre node UI e entidade backend (`block` ou `gate`);
- metadados visuais nao usados pelo engine.

Criar um contrato de UI antes do editor completo. Opcoes:
1. Persistir `ui_layout` como propriedade JSON/string no `:System`.
2. Criar endpoints dedicados:
   - `GET /systems/{system}/canvas`
   - `PUT /systems/{system}/canvas`
3. Reconstituir layout automaticamente a partir do grafo apenas quando nao houver layout salvo.

Recomendacao v1: `GET/PUT /canvas`, mantendo engine e analises intactos.

---

## 3. Design System

**Paleta**

```css
--bg-base:       #0f1117; /* canvas escuro */
--bg-surface:    #1a1d27; /* paineis, sidebar, modais */
--bg-elevated:   #242736; /* cards, dropdowns */
--border:        #2e3147;
--accent:        #4f7fff;
--success:       #2d9e5f; /* R >= 0.90 */
--warning:       #d4920a; /* R 0.70-0.90 */
--danger:        #c0392b; /* R < 0.70 */
--text-primary:  #e8eaf0;
--text-muted:    #6b7280;
--text-code:     #a8b3cf;
```

**Tipografia**
- Interface: Inter, com fallback system.
- Dados/metricas: JetBrains Mono para R(t), MTTF, lambda, beta, IC e custos.
- Hierarquia: 11px labels, 13px body, 15px titulos de painel, 20px titulos de tela.

**Assinatura visual:** os blocos RBD no canvas usam a mesma linguagem do diagrama SVG: retangulos tecnicos, borda colorida por R(t), nome no topo, metricas em mono. O canvas e o diagrama operacional.

---

## 4. Telas

### 4.1 Login / Registro

URLs: `/login`, `/register`

Form minimalista centralizado:
- usuario/email;
- senha;
- entrar/criar conta;
- mensagem clara para erro 401/409/422.

Na v1, o campo pode se chamar "usuario ou email", porque o backend atual usa `username`.

### 4.2 Dashboard

URL: `/`

Lista de sistemas do usuario:
- nome do sistema;
- quantidade de blocos/gates quando disponivel;
- ultimo R(t)/summary quando houver endpoint agregado;
- data do ultimo calculo quando disponivel;
- abrir/deletar;
- criar novo sistema.

Para MVP, nao bloquear o dashboard por metricas historicas. Se nao houver endpoint agregado, mostrar apenas nome e acoes.

### 4.3 Editor RBD

URL: `/systems/:id`

**Layout**

```text
┌──────────┬────────────────────────────────┬───────────────────┐
│          │   TOOLBAR                      │                   │
│ PALETA   │────────────────────────────────│  PAINEL DIREITO   │
│          │                                │  propriedades     │
│ Block    │                                │  ou resultado     │
│ Series   │         CANVAS                 │                   │
│ Parallel │       React Flow               │                   │
│ Koon     │                                │                   │
└──────────┴────────────────────────────────┴───────────────────┘
```

**Paleta**
- Bloco
- Gate serie
- Gate paralelo
- Gate k/n

**Canvas**
- Pan/zoom.
- Nodes customizados.
- Edges com handles de entrada/saida.
- Snap to grid opcional.
- Minimap apos o fluxo basico estar estavel.

**No Block**

```text
┌─────────────────────┐
│  Bomba_A            │
├─────────────────────┤
│  non_repairable     │
│  Lognormal          │
│  MTTF  4.800 h      │
│  R(t)  0.8159       │
└─────────────────────┘
```

O subtitulo deve refletir o modelo real do backend:
- `non_repairable`
- `replaceable`
- `failure_modes`
- `repairable_crow`
- `repairable_failure_modes`

**Toolbar**
- `Salvar`
- `Calcular`
- `Summary`
- `Simular RAM`
- `ARINC-IC`
- `Otimizar`
- `BOCPD`
- `Diagrama SVG`
- `Relatorio PDF`

As acoes analiticas abrem modal compacto para parametros (`t`, `bx`, `N`, `T_missao`, `MTBF target`, `f_max`, `hazard_lambda`).

### 4.4 Painel direito

Dois estados: propriedades e resultados.

**Propriedades do bloco**

Campos base:
- nome;
- tipo de modelo (`model_type`);
- TTFs;
- suspensos/censurados;
- repair times;
- policy de reparo;
- efetividade `q` quando Kijima;
- custo PMM;
- codigo BOM;
- feasibility;
- r_max;
- modos de falha quando aplicavel.

O formulario deve ser guiado por `model_type`, escondendo campos invalidos:
- `non_repairable`: TTF/suspended, sem retorno ao serviço na simulação RAM.
- `replaceable`: TTF de peças individuais e suspensões; `repair_times` representa a duração da troca até o retorno ao serviço, sem Crow-AMSAA.
- `repairable_crow`: TBF sequenciais do mesmo item + tempos de reparo, com processo de falhas Crow-AMSAA.
- `failure_modes`: modos de falha concorrentes, sem retorno ao serviço.
- `repairable_failure_modes`: modos de falha concorrentes + retorno ao serviço após reparo.

**Propriedades de gate**
- nome;
- tipo (`series`, `parallel`, `koon`);
- `k` apenas para `koon`;
- conexoes de entrada/saida.

**Resultados**
- `calc`: R(t), MTTF, Bx, IB, CI, processos de falha/reparo.
- `summary`: tipo do modelo, topologia, metricas principais.
- `simulate`: A_mean, IC, A(t), ENF, notas de reparo.
- `arinc-ic`: alvo, gaps, blocos incluidos/excluidos.
- `optimize`: R alvo por bloco e custo/feasibility.
- `bocpd`: regimes detectados por bloco/sistema.

---

## 5. Contratos de API Necessarios para UI

### Ja existentes

- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`
- `GET /systems`
- `POST /systems`
- `DELETE /systems/{name}`
- `GET /systems/{system}/blocks`
- `POST /systems/{system}/blocks`
- `PATCH /systems/{system}/blocks/{block}/ttf`
- `PATCH /systems/{system}/blocks/{block}/cost`
- `PATCH /systems/{system}/blocks/{block}/feasibility`
- `POST /systems/{system}/blocks/{block}/connect`
- `GET /systems/{system}/gates`
- `POST /systems/{system}/gates`
- `POST /systems/{system}/gates/{gate}/connect`
- `GET /systems/{system}/summary`
- `GET /systems/{system}/calc`
- `GET /systems/{system}/simulate`
- `GET /systems/{system}/arinc-ic`
- `GET /systems/{system}/optimize`
- `GET /systems/{system}/diagram`
- `GET /systems/{system}/report`
- `GET /systems/{system}/bocpd`
- `GET /systems/{system}/blocks/{block}/bocpd`

### A criar ou confirmar

- `GET /systems/{system}/canvas`
- `PUT /systems/{system}/canvas`
- `PATCH /systems/{system}/blocks/{block}` para editar campos alem de TTF/cost/feasibility, ou fluxo delete/recreate com cuidado.
- `PATCH /systems/{system}/gates/{gate}` para editar nome/tipo/k, ou fluxo equivalente.
- Endpoint agregado opcional para dashboard: `GET /systems/overview`.

---

## 6. Plano de Implementacao por Fases

### Fase 0 - Contratos e backend minimo para UI (1-2 sessoes)

- Decidir e documentar storage de token v1: memoria + `sessionStorage`.
- Ajustar CORS para o frontend React.
- Implementar multi-tenant real ou declarar explicitamente `AUTH_REQUIRED=false` para MVP local.
- Criar contrato `SystemCanvas` e endpoints `GET/PUT /canvas`.
- Persistir layout visual sem mudar engine.
- Adicionar testes de isolamento por usuario se multi-tenant entrar nesta fase.

### Fase 1 - Scaffold React (1 sessao)

- Vite + React + TypeScript dentro de `frontend/`.
- React Router: `/login`, `/register`, `/`, `/systems/:id`.
- Tailwind ou CSS modules com tokens do design system.
- Cliente HTTP com Bearer token.
- Zustand para auth, canvas e resultados.
- Substituir o terminal HTTP atual por UI React, preservando exemplos no README.

### Fase 2 - Auth e Dashboard (1 sessao)

- Login/registro usando endpoints existentes.
- Guard de rota.
- Logout local.
- Dashboard com `GET /systems`.
- Criar/deletar sistema.
- Estados vazio, loading e erro.

### Fase 3 - Editor read-only e bootstrap do canvas (1 sessao)

- Carregar blocos/gates existentes.
- Carregar layout salvo via `/canvas`.
- Gerar layout automatico quando `/canvas` ainda nao existir.
- Renderizar nodes e edges no React Flow.
- Abrir painel de propriedades em modo leitura.

### Fase 4 - Edicao de topologia (2 sessoes)

- Drag-and-drop da paleta.
- Criar blocos/gates no backend.
- Conectar blocos em gates e gates em sistema/gates.
- Salvar layout visual.
- Deletar nodes/edges quando houver endpoint seguro ou fluxo definido.
- Validar que o grafo salvo e o grafo calculado sao a mesma topologia.

### Fase 5 - Painel de propriedades completo (1-2 sessoes)

- Formularios guiados por `model_type`.
- Validacoes alinhadas ao Pydantic do backend:
  - TTF > 0;
  - minimo de 2 TTFs para ajuste;
  - blocos reparaveis com ao menos 2 repair_times;
  - feasibility em `[0, 1)`;
  - r_max em `(0, 1]`;
  - Kijima com `q` em `(0, 1)`.
- Questionario de feasibility.
- Modos de falha concorrentes.

### Fase 6 - Analises e resultados (2 sessoes)

- Toolbar com `calc`, `summary`, `simulate`, `arinc-ic`, `optimize`, `bocpd`.
- Modais de parametros.
- Painel de resultados por tipo.
- Atualizar metricas visuais dos blocos apos `calc`/`summary`.
- Download de SVG e PDF.
- Tratamento claro para erros de dominio, por exemplo ARINC-IC nao aplicavel a sistema reparavel.

### Fase 7 - Polimento e producao (1 sessao)

- Minimap.
- Atalhos: Delete, Ctrl+S.
- Toasts.
- Error boundaries.
- Responsividade minima para tablet.
- Nginx/reverse proxy se necessario.
- Revisao do README do frontend.

---

## 7. Estrutura de Arquivos

Manter o app dentro de `frontend/` para substituir o terminal estatico atual.

```text
frontend/
├── Dockerfile
├── README.md
├── package.json
├── vite.config.ts
├── index.html
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── router.tsx
    ├── api/
    │   ├── client.ts
    │   ├── auth.ts
    │   ├── systems.ts
    │   ├── blocks.ts
    │   ├── gates.ts
    │   ├── canvas.ts
    │   └── analysis.ts
    ├── store/
    │   ├── auth.ts
    │   ├── canvas.ts
    │   └── results.ts
    ├── pages/
    │   ├── Login.tsx
    │   ├── Register.tsx
    │   ├── Dashboard.tsx
    │   └── Editor.tsx
    ├── components/
    │   ├── canvas/
    │   │   ├── BlockNode.tsx
    │   │   ├── GateNode.tsx
    │   │   ├── Palette.tsx
    │   │   └── CanvasToolbar.tsx
    │   ├── panels/
    │   │   ├── BlockProperties.tsx
    │   │   ├── GateProperties.tsx
    │   │   ├── ResultsPanel.tsx
    │   │   └── FeasibilityQuestionnaire.tsx
    │   └── ui/
    │       ├── Badge.tsx
    │       ├── MonoValue.tsx
    │       ├── Modal.tsx
    │       └── Toast.tsx
    ├── types/
    │   ├── api.ts
    │   └── canvas.ts
    └── utils/
        ├── graph-to-flow.ts
        ├── flow-to-canvas.ts
        └── reliability-color.ts
```

---

## 8. Modificacoes no Backend Existente

**Prioridade alta**

1. Multi-tenant real, se a UI for entregue com login em ambiente compartilhado.
2. Endpoints de canvas/layout.
3. Endpoint de update completo para bloco/gate, ou decisao documentada de recriacao.
4. Respostas de erro consistentes para a UI (`detail` legivel e status correto).

**Prioridade media**

1. `GET /systems/overview` para dashboard com ultimo snapshot.
2. Endpoint para exportar topologia completa em um payload unico.
3. Refresh token/cookie httpOnly.
4. Nginx para servir frontend + API no mesmo host.

**O que nao deve mudar para a UI**

- Engine analitica.
- Simulacao RAM.
- Geracao de SVG/PDF.
- Semantica dos modelos de bloco.
- CLI, exceto ajustes de auth/multi-tenant se inevitaveis.

---

## 9. Docker Compose Alvo

MVP local:

```yaml
services:
  neo4j:
    image: neo4j:5-community

  timescaledb:
    image: timescale/timescaledb:latest-pg16

  api:
    build: .
    ports: ["8000:8000"]
    environment:
      NEO4J_URI: bolt://neo4j:7687
      TSDB_URL: postgresql://...
      AUTH_REQUIRED: "true"

  frontend:
    build: ./frontend
    ports: ["5174:80"]
    depends_on: [api]
```

Producao futura:
- adicionar `nginx`;
- servir frontend em `/`;
- proxy `/api` para FastAPI;
- ajustar CORS ou eliminar CORS usando mesma origem;
- trocar token em storage por cookie httpOnly.

---

## 10. Estimativa de Esforco

| Fase | Entrega | Sessoes estimadas |
|---|---|---:|
| 0 | Contratos + backend minimo para UI | 1-2 |
| 1 | Scaffold React | 1 |
| 2 | Auth + dashboard | 1 |
| 3 | Editor read-only + layout | 1 |
| 4 | Edicao de topologia | 2 |
| 5 | Propriedades completas | 1-2 |
| 6 | Analises + resultados + downloads | 2 |
| 7 | Polimento + producao | 1 |
| **Total** | | **~10-12 sessoes** |

---

## 11. Decisoes de Design Documentadas

| Decisao | Escolha v1 | Justificativa |
|---|---|---|
| Canvas library | React Flow | Bom suporte a grafos editaveis e nodes customizados |
| Local do frontend | `frontend/` | Aproveita Dockerfile/README atuais e evita novo diretorio paralelo |
| Auth | JWT Bearer existente | Alinha com backend atual e reduz escopo do MVP |
| Token storage | Memoria + `sessionStorage` | Simples para v1; cookie httpOnly fica como hardening futuro |
| Estado global | Zustand | Leve e suficiente para auth/canvas/resultados |
| Persistencia visual | `GET/PUT /canvas` | Separa layout de UI da topologia usada pelo engine |
| Multi-tenant | owner no Neo4j + filtro em db.py | Necessario para login representar isolamento real |
| Tipografia de dados | JetBrains Mono | Numeros tecnicos precisam de alinhamento e leitura rapida |
| Paleta | Dark tecnica | Reduz fadiga no editor e combina com canvas denso |
| Dashboard | Simples primeiro | Evita depender de snapshots agregados antes do contrato existir |

---

## 12. Riscos Principais

| Risco | Impacto | Mitigacao |
|---|---|---|
| Login sem multi-tenant real | Usuario ve/edita sistema de outro usuario | Implementar owner antes de ambiente compartilhado |
| Canvas salvo nao bate com grafo calculado | Resultado tecnico incorreto | Testes de round-trip: React Flow -> backend -> raw -> calc |
| Edicao parcial de bloco/gate insuficiente | UI nao consegue alterar modelo depois de criado | Criar PATCH completo ou fluxo seguro de recriacao |
| Modelos de bloco complexos demais para formulario unico | UX confusa e erros 422 frequentes | Formularios guiados por `model_type` |
| Dashboard caro | Muitas chamadas por sistema | Comecar simples; criar `/systems/overview` depois |
| Token em sessionStorage | Exposicao em caso de XSS | Hardening futuro com cookie httpOnly |
