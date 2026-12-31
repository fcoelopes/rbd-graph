# BCO no editor do RBD Graph

O objetivo é minimizar o custo incremental de uma única parada, sujeito a uma meta de confiabilidade para a missão. Os componentes são binários e independentes. Não há reparo durante a missão, efeito de carga, custos compartilhados nem limites de equipe. Para ativos reparáveis, o cenário representa a sobrevivência até a primeira falha após a parada. Essa métrica não mede disponibilidade.

## Alternativas de melhoria por bloco

Em **Mais análises → Otimizar BCO → Modalidade → Alternativas de melhoria · Ci**, escolha o bloco. Use **+ Alternativa** para cadastrar até 50 propostas por ativo. Informe nome único, Ci total em reais e distribuição pós-intervenção. Salve as propostas antes de trocar de bloco. Para editar ou remover uma proposta, altere a linha ou use **Remover** e salve novamente.

- Weibull usa forma β e escala η em horas.
- Exponencial usa taxa λ por hora.
- Normal usa média e desvio padrão em horas.
- Lognormal usa média e desvio padrão do logaritmo natural do tempo em horas.

Informe a missão e a meta e clique em **Salvar RBD e otimizar**. Cada ativo pode receber uma proposta ou manter o projeto de referência por R$ 0. Para um pacote de ações no mesmo ativo, cadastre uma única proposta com custo e desempenho conjuntos. Compare a sobrevivência de idade zero na mesma missão. As previsões são hipóteses de engenharia e não alteram os TTFs. Propostas que não elevam a confiabilidade nesta missão ficam fora da busca. Os limites da curva contínua não restringem o desempenho informado das propostas.

O BCO minimiza a soma dos custos de melhoria (Ci) em centavos. O custo preventivo (Cp) e o corretivo (Cf) não entram nessa soma. Até 100.000 combinações a enumeração verifica a solução. Acima disso o resultado é heurístico. A coluna de ação indica o projeto escolhido. Alterar a missão recalcula todas as probabilidades.

A API salva o conjunto do bloco em PUT /systems/{system}/blocks/{block}/improvements. Exemplo de primeira gravação

```json
{"revision":0,"alternatives":[{"name":"Retrofit","ci":12500,"model":"exponential","params":{"lambda_":0.00015}}]}
```

Consulte catalog em GET /systems/{system}/bco/inputs. A ausência de revisão equivale a zero. A gravação incrementa revision e rejeita edição desatualizada com HTTP 409. POST /systems/{system}/bco usa as revisões dos blocos salvos, por exemplo

```json
{"mode":"portfolio","hours":120,"target":0.98,"revisions":{"A":1,"B":0}}
```

O JSON exportado registra as premissas. Reabrir o cenário recupera missão e meta e usa o cadastro vigente, sem sobrescrever as propostas.

## Manutenção pelo editor

1. Abra um RBD conectado e escolha **Mais análises → Otimizar BCO**. A missão começa com o valor do editor e pode ser alterada no diálogo para testar outros horizontes sem mudar o editor.
2. Informe a meta e a idade virtual atual por TAG. O cadastro não registra a idade atual. O último TTF e as suspensões não a determinam.
3. Confira a distribuição selecionada pelo motor por AICc a partir dos TTFs e suspensões. Para Weibull, a tela mostra β e η. Também são aceitas normal, lognormal e exponencial. Blocos sem ajuste, com modos concorrentes ou Crow-AMSAA impedem a execução automática.
4. Manter custa zero. A preventiva usa custo_pmm (Cp) e conserva a fração repair_effectiveness_q da idade. Para blocos sem reparo, assume-se renovação preventiva com q = 0. Valide essa hipótese antes de decidir. Sem Cp, só é possível manter. Cp igual a zero permite preventiva gratuita. O custo corretivo (Cf) aparece como referência e não entra no orçamento da parada.
5. **Salvar RBD e otimizar** salva o canvas e consulta novamente os dados dos ativos. A análise não altera o cadastro.
6. Exporte o JSON antes de fechar. Na reabertura, o modo automático recupera a missão, a meta e as idades e atualiza os ajustes e custos pelo cadastro. **Simulação manual** permite hipóteses alternativas de Weibull, revisão e troca. Importar o exemplo abaixo ativa esse modo.

Se a tela mostrar **Meta inviável**, o melhor plano disponível ainda fica abaixo da meta para a missão informada. Em missões muito longas, a sobrevivência pode ser tão pequena que aparece como 0,000%; isso não indica falha de convergência. Teste uma missão menor ou revise os dados de vida e a meta.

## Exemplo de bombeamento

Use 4.000 h e as TAGs abaixo. Construa as duas rotas compartilhando o mesmo quadro e a mesma válvula.

- Início → QGBT-01 → M-101A → B-101A → V-01 → Fim
- Início → QGBT-01 → M-101B → B-101B → V-01 → Fim

Importe [bco-pumping.json](examples/bco-pumping.json). Os dados são simulados. Para meta de 98%, o custo mínimo é R$ 40.200 e a confiabilidade é 98,02986%. Revise o quadro, o motor A e as duas bombas. Troque a válvula e mantenha o motor B.

## API e validação

GET /systems/{system}/bco/inputs apresenta os ajustes e custos. POST /systems/{system}/bco no modo automático recebe, por exemplo, `{"hours":360,"target":0.98,"ages":{"A":1200,"B":300}}`. O servidor lê novamente os blocos e devolve as premissas usadas em inputs. A sobrevivência condicional é S(v+H)/S(v).

No modo manual, POST /systems/{system}/bco recebe o formato do [exemplo](examples/bco-pumping.json), com meta entre 0 e 1 e seed opcional (42). Use a autenticação e o cabeçalho Idempotency-Key já adotados pela API. Para chamadas diretas com JSON exportado pela tela, envie apenas hours, target, components e opcionalmente seed. Os custos são comparados em centavos.

Para Weibull, o motor calcula R(H|v) = exp((v/η)^β − ((v+H)/η)^β). Avalia série, paralelo e votação k de n com probabilidades distintas. Aceita até 100 componentes e 256 gates numa árvore sem repetições. A tela usa os ativos do diagrama atual. Para subsistemas externos expandidos com nomes qualificados, use a API com as TAGs expandidas. Redes não redutíveis a árvore exigem outro modelo.

A variante discreta BCO usa 48 abelhas e 120 ciclos. Cada abelha tenta alterar a ação de um componente. Ordenação por déficit de meta, custo e confiabilidade, seguida de retenção da elite, recrutamento e exploração. O plano de máxima confiabilidade inicializa a busca e permite detectar metas inviáveis.

| method | Interpretação |
|---|---|
| baseline | A configuração atual atende com custo zero |
| infeasible | A melhor combinação técnica não alcança a meta |
| exact | Até 100.000 combinações, busca exata após o BCO. A tela mostra ambos os resultados |
| bco | Apenas a solução heurística, sem garantia de mínimo global |

Testes: execute `PYTHONPATH=src python -m pytest tests/test_bco.py` e, em frontend, `npm test` e `npm run build`.

## BCO contínuo para melhorias de engenharia

Em **Mais análises → Otimizar BCO → Modalidade**, escolha **BCO contínuo · Melhorias**. A manutenção continua sendo a modalidade inicial. O modo contínuo aloca metas de confiabilidade por ativo para a missão, sem modificar o cadastro, os ajustes de vida ou a topologia. A API lê os parâmetros do sistema salvo. Exemplo de corpo para POST /systems/{system}/bco

```json
{"mode":"continuous","hours":120,"target":0.95,"scale":"relative","seed":42}
```

A referência é a sobrevivência do ativo novo na duração indicada. Não inclua o custo de restauração no valor de melhoria nem suponha que um ativo envelhecido já entrega a referência. Os dois cenários são independentes. Para uma instalação existente, valide as intervenções que permitem atingir cada meta e orce a restauração separadamente.

O modelo segue [Abdullah e Hassan (2021)](https://doi.org/10.1088/1742-6596/1999/1/012081), equações 2.1 e 4.1. Para a meta de bloco R, referência L, limite U (R Max) e fator f (Feasibility), o custo incremental é

`a × [exp((1 − f) × (R − L)/(U − R)) − 1]`.

Subtrair a constante a zera o custo sem melhoria e preserva o minimizador. Quanto maior f, menor o custo para o mesmo ganho. O cadastro aceita 0 ≤ f < 1. Com U ≤ L, preserva-se L e o bloco fica sem margem. Para U > L, atingir U exigiria custo infinito. O limite sistêmico é teórico. A meta já satisfeita custa zero.

- relative usa a = 1 em unidades de custo.
- ci usa a escala opcional ci_scale em reais de cada bloco, calibrada separadamente no cadastro de propostas. O antigo scale=cp foi retirado. O editor abre esses cenários em escala relativa com aviso. Clientes da API devem usar relative ou ci.

A implementação usa 40 abelhas, 50 ciclos, recrutamento entre as 10 melhores, exploração, projeção na meta por bisseção e refinamento local SLSQP. Esses parâmetros são escolhas de implementação. A solução é heurística, sem prova de mínimo global. A fórmula é aplicável à árvore suportada pelo editor, incluindo votação. Não há reprodução do grafo em ponte do artigo nem otimização da arquitetura.

O JSON exportado inclui as premissas e os resultados. Ao reabrir, a missão e a meta são recuperadas do arquivo; os dados dos ativos são atualizados pelo cadastro. Os testes em tests/test_continuous_bco.py incluem solução analítica, custo incremental, blocos sem margem e metas inviáveis.
