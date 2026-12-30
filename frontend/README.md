# Interface RBD Graph

A interface atual usa React, Vite e React Flow. O canvas permite criar e conectar blocos, gates e sistemas.

## Desenvolvimento local

Com a API em `http://localhost:8000`:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Abra `http://localhost:5174`. O Vite recompila a interface automaticamente quando os arquivos em `src/` mudam e encaminha `/auth` e `/systems` para a API. Para usar outra API, defina `VITE_API_PROXY_TARGET` antes de iniciar o servidor.

O comando `python3 -m http.server 5174` não executa Vite nem compila o TypeScript do `index.html` de desenvolvimento.

Nas planilhas de TTF/TBF e suspensões, a coluna **Qtd.** permite registrar tempos repetidos em uma linha. Ao salvar, cada quantidade é expandida para a lista de observações usada nos cálculos; ao reabrir o bloco, valores consecutivos iguais são agrupados novamente.

O botão **ARINC-IC** abre os parâmetros de tempo, MTBF alvo do sistema e limite de feasibility. A alocação aparece no painel lateral; blocos reparáveis ou sistemas mistos recebem a mensagem de validação da API. Após executar a alocação, o relatório PDF inclui os parâmetros ARINC-IC.


## Custo ótimo de manutenção

No painel de cada bloco, use o **Custo PMM** existente como custo preventivo (Cp) e informe o **Custo corretivo (Cf)** na mesma moeda. Para calcular a manutenção, ambos devem ser positivos e Cf deve ser maior que PMM.

Clique em **Custo ótimo** no editor, escolha o bloco e o horizonte máximo. A curva mostra o custo esperado por hora para a política de substituição preventiva por idade: `C(T) = [Cp·R(T) + Cf·(1−R(T))] / ∫₀ᵀ R(u)du`. O resultado indica o melhor intervalo dentro do horizonte informado; se cair na borda, amplie o horizonte antes de tomar uma decisão. A análise pressupõe ciclos independentes e peça restaurada a novo após cada substituição. Blocos Crow-AMSAA não usam esta política.

O relatório PDF inclui automaticamente uma seção e um gráfico para cada bloco não reparável com PMM e custo corretivo cadastrados. O horizonte padrão do PDF é `10 × t`; se a análise **Custo ótimo** tiver sido executada antes do download, o relatório usa o bloco e o horizonte daquela análise e lê os custos salvos no bloco.


## Template de sistema misto (Fig. 2.2)

Em **Sistemas → Templates**, clique em **Sistema misto (Fig. 2.2)**. O editor cria a topologia `a · { [b · ((c · d) ∥ e)] ∥ [(g ∥ h) · f] } · k`, com os gates série e paralelo aninhados e na ordem da figura.

A imagem informa apenas confiabilidades pontuais, sem o tempo de missão nem amostras de falha. Por isso os nove blocos são criados sem TTF. Preencha os TTFs de cada bloco antes de calcular. Para os valores mostrados na figura, a confiabilidade estrutural é **67,665%** no mesmo instante em que essas confiabilidades individuais foram medidas.

## CLI no frontend

Crie ou abra um sistema na página **Sistemas**. No editor, o ícone do painel inferior abre o terminal. Os comandos `rbd` usam os mesmos nomes e opções da CLI Python, incluindo `-s`, `--type`, `--ttf`, `--gate` e `--to`. O RBD aberto é o sistema padrão, então `-s` pode ser omitido. Se informado, o nome de `-s` deve ser o sistema aberto no editor. Digite `help` para ver os comandos aceitos e use ↑/↓ para navegar no histórico.

Exemplo equivalente à sequência da CLI:

```text
rbd system create "SYS_TESTE"
rbd gate add "G_ROOT" --type series
rbd block add "Motor" --ttf 3200,2800,3500,2600,3100
rbd block connect "Motor" --gate "G_ROOT"
rbd gate root "G_ROOT"
rbd calc --t 2000 --bx 10
```

Na CLI Python executada no shell, use `export RBD_SYSTEM="RBD"` para omitir `-s` nos comandos de bloco e gate e o nome do sistema em comandos como `rbd calc --t 2000` e `rbd system topology`. O `-s` ou argumento explícito prevalece sobre a variável.

`rbd gate add` somente cria o gate. Use `rbd gate connect` ou `rbd gate root` para formar a topologia. Para modos de falha, use `rbd block mode-add BLOCO -s SISTEMA --name MODO --ttf TEMPOS`; `mode-append` e `mode-list` também estão disponíveis. O terminal aceita ainda `rbd system list/topology`, `rbd gate list`, `rbd block list` e `rbd summary`. Comandos que não estão disponíveis no frontend mostram um erro explícito.

Os comandos `rbd` usam as conexões do grafo como fonte do cálculo, como na CLI Python. O canvas mantém essas conexões visíveis. Ao ligar um bloco já posicionado a um gate, o bloco permanece no lugar e uma linha indica a ligação; o **+** do gate ainda cria um bloco dentro dele. Os atalhos anteriores (`gate add`, `block add`, `mode add`, `connect`, `calc`) continuam aceitos. Nas listas de tempos, o frontend aceita também `400x3` para registrar três observações de 400 h.

Para criar dois ramos em paralelo no canvas, adicione um **Gate paralelo** e use **+ Ramo** duas vezes no cabeçalho dele. Escolha o tipo de gate de cada ramo (normalmente **Gate série**) e adicione os blocos dentro de cada um. O botão **+** na saída do gate cria a próxima etapa em série.

Os três ícones no canto superior direito mostram ou ocultam a paleta esquerda, o terminal inferior e o painel direito. O canvas cresce para ocupar o espaço disponível. O logo da paleta continua alternando entre o menu completo e o modo compacto.

## Tipos de comportamento

| Tipo no editor | Dados de falha | Retorno ao serviço | Uso do tempo de retorno |
| --- | --- | --- | --- |
| Não reparável (sem retorno) | TTF de itens e suspensões | Não ocorre | Não se aplica |
| Substituível (troca após falha) | TTF de peças individuais e suspensões | A peça é trocada | Tempo de troca/retorno, informado no campo TTR |
| Modos de falha (sem retorno) | TTF por modo concorrente | Não ocorre | Não se aplica |
| Reparável (Crow-AMSAA) | TBF sequenciais do mesmo item | O mesmo item é reparado | Tempo de reparo; o modelo de falhas segue Crow-AMSAA |
| Modos de falha (com retorno) | TTF por modo concorrente | O serviço é restaurado após a falha | Tempo de reparo/retorno |

Em **Substituível**, “tempo de troca/retorno” é a indisponibilidade do sistema até instalar outra peça; não significa reparo físico da peça que falhou. No cálculo de confiabilidade de missão, o bloco ainda usa a distribuição de vida ajustada aos TTFs. O tempo de retorno entra na simulação RAM de disponibilidade. Se nenhum tempo for informado para um tipo com retorno, a API usa o fallback de 1 h. Os identificadores internos (`replaceable`, `repairable_crow` etc.) permanecem iguais para preservar os dados existentes. Nos tipos baseados em modos de falha, salve o tipo do bloco e use **Adicionar** em **Modos de falha** para cadastrar cada modo pelo nome, com seus TTFs e suspensões (tempo e quantidade). Os TTFs gerais do bloco não entram no cálculo desses tipos. É possível editar ou excluir cada modo no mesmo painel. O tipo com retorno usa ainda os tempos de reparo/retorno informados no bloco.

## Docker Compose

```bash
docker compose up -d --build --no-deps frontend
```

Abra `http://localhost:5175`. O frontend do Docker é uma imagem estática; depois de mudar `src/`, reconstrua somente o serviço `frontend` para ver a nova versão. Esse comando não reinicia os bancos de dados.

## Build local

```bash
cd frontend
npm run build
```

Os arquivos gerados ficam em `dist/`.
