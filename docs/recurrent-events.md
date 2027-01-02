# Eventos recorrentes com covariáveis

Em **Histórico e versões → Eventos recorrentes**, escolha uma versão calculada.
Use o histórico do bloco Crow, marque unidades comparáveis da mesma versão em
**Usar frota Crow** ou experimente a frota fictícia de dez motores. O estudo é
temporário. Não modifica o grafo, os dados de vida, os priors ou os snapshots.

## Exposição operacional

O painel acumula os TBFs e divide o tempo em cada falha e mudança de covariável.
O intervalo (início, fim] inclui a falha na extremidade direita. Uma mudança que
começa nesse instante vale para a exposição seguinte. O encerramento por tempo
inclui o período sem falhas após o último evento. O TTR não é tempo em risco.
Se a entrada original usar calendário, converta antes para horas de operação.

Podem ser usadas covariáveis numéricas, binárias e categóricas fixas ou por
intervalo. O prefixo S indica uma variável compartilhada pelo sistema. Confira
a origem dos relógios, a unidade e a equivalência das condições entre ativos.
Variáveis fixas em um único motor não permitem estimar um efeito. Leituras só
no momento da falha não descrevem a exposição anterior e são excluídas. O painel
pré-seleciona até 12 variáveis completas que variam na amostra. Confira a seleção
antes de ajustar. Leituras ausentes não são imputadas. As categorias são comparadas
à primeira em ordem lexicográfica. Até 12 coeficientes após a expansão.

## Importar intervalos

Exemplo de formato CSV simples, com tempos totais por ativo mesmo para PWP gap.
O recorte abaixo ilustra o formato e não garante um ajuste identificável.

```csv
id;inicio;fim;evento;carga
M1;0;100;1;70
M1;100;140;0;70
M1;140;190;1;85
M1;190;220;0;85
M2;0;150;1;80
M2;150;220;0;80
```

Use 1 para falha no fim da linha e 0 para intervalo sem falha. Ordene cada
unidade sem sobreposições. Lacunas ficam fora da integral e dos conjuntos em
risco. PWP pressupõe que o histórico de falhas anterior esteja completo.
Não inclua como covariável informação que só se tornou conhecida após a falha.

## Escolha do modelo

- **Andersen–Gill** usa intensidade basal comum e mantém o relógio total
  após cada retorno ao risco.
- **PWP total** estratifica pela ordem da próxima falha, mantendo a idade
  total da unidade. Só concorre para a falha k quem já apresentou k − 1 falhas.
- **PWP gap** usa os mesmos estratos e reinicia o relógio na última falha.
  Uma simples mudança de covariável não reinicia o relógio.
- **NHPP** ajusta a lei de potência de Crow por máxima verossimilhança.
  Para uma condição constante x no intervalo (a,b], a média de falhas é
  λ exp(γᵀ(x − média)) (b^β − a^β). A média das covariáveis é ponderada pela
  exposição. A probabilidade de nenhuma falha é exp(−média de falhas).
  Os perfis A e B são mantidos constantes para projetar a mesma missão a
  partir da mesma idade. Sem covariáveis, o NHPP reduz-se ao Crow básico.
  O modelo pressupõe incrementos independentes condicionais e reparo mínimo.

AG e PWP estimam efeitos relativos por verossimilhança parcial com empates de
Breslow e variância robusta agrupada por unidade. Requerem múltiplas unidades
e contraste dentro dos conjuntos em risco. Poucos grupos comprometem os ICs.
No NHPP, os erros padrão vêm da informação observada da verossimilhança
perfilada. As razões e os ICs de Wald são por unidade ou categoria de referência.
Não compare log-verossimilhanças parciais com a completa do NHPP.

## API e validação

GET `/systems/{system}/blocks/{block}/versions/{version}/recurrent` aceita
`fleet=true`. POST `/systems/analysis/recurrent` recebe `model` (ag, pwp_total,
pwp_gap ou nhpp), `features`, `rows` (subject, start, stop, event, values),
`age`, `mission` e `profiles` (dois índices a partir de zero). Máximo de 10.000
intervalos. Idade, missão e perfis só entram na previsão do NHPP.

As regressões verificam os coeficientes sem empates contra o
CoxTimeVaryingFitter do lifelines 0.30.3, conjuntos de risco com empates e
variância agrupada por enumeração direta, a integral do NHPP e o exemplo
Crow-AMSAA com 22 falhas em 620 h. Nenhuma nova dependência de produção.
