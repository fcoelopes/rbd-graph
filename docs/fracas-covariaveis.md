# Registro de falhas e covariáveis

Selecione um bloco e clique em **+ Registrar falha**. Em blocos com riscos
competitivos, use o botão do modo desejado. Salve primeiro as mudanças na ficha
do bloco. Informe somente o tempo ou expanda os detalhes para registrar a data,
o modo, a causa, a ação, a classe de crescimento, a efetividade e observações.
O TTR é opcional nos blocos que admitem restauração. Selecione uma linha do
histórico para complementá-la ou corrigir o tempo. Recalcule a missão após salvar.

- Para dados de vida use TTF. Em Crow, escolha TBF ou TTE. Depois de 620 h,
  registrar TTE de 700 h acrescenta TBF de 80 h. Alterar um intervalo desloca
  os eventos posteriores. Ajuste o encerramento por tempo se necessário.
- A primeira falha pode ser registrada antes de haver amostra para um ajuste.
- A lista de tempos continua disponível. Após salvar o histórico, mantenha o
  prefixo vinculado ao acrescentar lotes e faça correções pelo registro.
  TTRs antigos não são associados automaticamente. Informar um TTR no registro
  adiciona uma nova amostra, portanto evite repetir reparos já lançados em lote.
  Ao excluir um modo, suas amostras de reparo permanecem no bloco sem vínculo.
- Em RGA → Crow Extended, selecione o motor e clique em **Carregar registros
  FRACAS**. Complete códigos ou classes ausentes na cópia de trabalho. O FEF
  é percentual na interface e fração na API. A classe e o FEF devem ser
  consistentes por código. A última ação preenchida por código aparece no estudo.
  O cálculo não grava projeções no bloco.

## Covariáveis

Registre números, categorias ou indicadores binários (0 ou 1). Use o escopo
local para o bloco ou modo selecionado. O escopo sistema compartilha valores
fixos ou intervalos entre blocos que usam o mesmo relógio operacional.
A edição de um valor compartilhado afeta todo o sistema.

Informe um valor fixo ou cole/importe uma coluna de dados por variável em CSV
simples, sem campos entre aspas. Use ponto e vírgula, tabulação ou vírgula.
Para decimais com vírgula use ponto e vírgula ou tabulação como separador.
O cabeçalho indicado na tela é opcional. A prévia mostra até dez linhas.

Por observação, F1 é a primeira falha e C1 a primeira censura na ordem expandida
dos respectivos lotes. Não há associação pela ordem cronológica entre as listas.

```csv
observação;valor
F1;85
C1;58
```

Por intervalo, informe horas de operação em ordem crescente, sem sobreposição.
Lacunas permanecem sem valor. O tempo final pode coincidir com o início seguinte.

```csv
início;fim;valor
0;100;65
100;180;72
180;230;91
```

Esta etapa registra as covariáveis para análises futuras. Os ajustes estatísticos
atuais continuam usando as amostras originais de falha, censura e reparo.

## API

GET e PUT em `/systems/{system}/blocks/{block}/occurrences` aceitam `?mode=nome`
para riscos competitivos. Leia o documento, preserve `revision`, IDs e ordem dos
eventos e envie o documento atualizado com `events` e `variables`. Para cada
novo evento use UUID e `time` positivo em horas (intervalo no Crow). O PUT retorna
204. Releia após salvar. Uma revisão desatualizada retorna 409.

A leitura de dados antigos não grava nada. O primeiro salvamento persiste
identificadores, detalhes locais e valores compartilhados junto às amostras
em uma transação Neo4j. Não há migração em massa.
