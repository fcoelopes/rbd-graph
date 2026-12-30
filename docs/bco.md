# BCO no editor do RBD Graph

O objetivo é minimizar o custo incremental de uma única parada, sujeito a uma meta de confiabilidade para a missão. Os componentes são binários e independentes. Não há reparo durante a missão, efeito de carga, custos compartilhados nem limites de equipe. Para ativos reparáveis, o cenário representa a sobrevivência até a primeira falha após a parada. Essa métrica não mede disponibilidade.

## Executar pelo editor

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
