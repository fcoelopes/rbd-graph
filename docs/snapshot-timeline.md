# Linha do tempo e detecção de mudanças

Calcule o sistema após salvar as alterações do FRACAS ou das covariáveis.
Selecione um bloco e abra **Histórico e versões → Linha do tempo e BOCPD**.
Escolha uma versão, o modo de falha quando houver e a série. A análise é
somente leitura. Trocar a versão ou a série descarta o resultado anterior.

## Como interpretar os registros

- Em Crow, cada falha mostra o intervalo TBF e a exposição acumulada. A data
  é a da ocorrência. O marcador verde identifica uma falha com ação registrada.
  A ação pode estar apenas planejada, especialmente na classe BD.
- Em dados de vida, os TTFs seguem a ordem cadastrada por bloco ou modo.
  Não se somam vidas de itens distintos. Suspensões são exibidas separadamente.
- As leituras por observação seguem F1, F2 ou C1, C2. Valores fixos aparecem
  no contexto. Leituras locais e compartilhadas por intervalo usam (início, fim]
  em horas de operação. Só são vinculadas a falhas com exposição acumulada.
  Lacunas permanecem sem leitura. Os intervalos são exibidos conforme cadastrados.
- Em séries de indicadores, as versões aparecem em ordem de gravação até a
  selecionada. Usam a mesma missão, modelo, cenário e Bx. Para cada combinação
  de total de falhas, total de suspensões e exposição, mantém-se a versão mais
  recente. Esse critério conservador também agrupa correções sem nova exposição.
  Verde sinaliza aumento na contagem de falhas com ação entre versões.

## BOCPD

O gráfico usa ordem amostral, sem interpolar períodos vazios. Analise somente
séries com ordem significativa. As últimas 500 observações são usadas. Cada
intervalo vale uma observação independentemente da duração. Séries categóricas,
binárias ou com leituras que misturam falhas e censuras não usam esse detector.
As estimativas sucessivas de snapshots podem compartilhar observações e ser
correlacionadas. Trate alertas como indícios para investigação.

Informe a duração esperada de um regime em observações (padrão 50) e clique em
**Executar BOCPD**. O modelo usa risco de reinício constante de 1/λ. A regra
de alerta usa o comprimento de regime mais provável (MAP), incluindo o caso
sem mudança desde a primeira amostra. Após pelo menos cinco observações no
regime, uma queda para no máximo o maior entre 2 e 20% do MAP anterior dispara
um alerta. Alertas separados por até três pontos são agrupados. A interface
habilita a ação a partir de seis observações. Os índices visuais começam em 1.
A tabela resume média, desvio padrão populacional e tendência de cada segmento.
O marcador laranja indica detecção, sem atribuir causa ou confirmar efetividade.

## API

- GET `/systems/{system}/blocks/{block}/versions/{version}/timeline` lê o
  documento congelado e os resumos comparáveis. Usa o nome original do bloco.
- POST `/systems/analysis/bocpd` recebe `values` (3 a 500 números finitos) e
  `hazard_lambda` (2 a 10000). Os índices da API começam em zero e o fim de
  cada segmento é exclusivo. O cálculo não grava novos snapshots.
- As rotas anteriores de BOCPD permanecem disponíveis. O motor mantém apenas
  a distribuição posterior da etapa corrente durante a recorrência.
