# Diagnóstico de aderência dos tempos de vida

O ajuste por máxima verossimilhança (MLE) e a seleção por AICc continuam independentes do alerta. Para cada família, a API informa AD* ajustado da biblioteca reliability, ad_p, ad_replicates e ad_reason. Use ad_warn somente como indicador de rejeição. Se ad_p for nulo, o diagnóstico é inconclusivo. Recalcule análises antigas para atualizar o alerta.

Para dados completos e independentes, o motor simula 1.000 amostras do mesmo tamanho, reestima os parâmetros e recalcula AD* com as mesmas posições de plotagem. A proporção corrigida é (1 + número de estatísticas iguais ou superiores à observada) / 1.001. Há rejeição se p < 0,05. O p-valor é por família, sem correção pela seleção via AICc. A ausência de rejeição não prova aderência, sobretudo em amostras pequenas.

A função de distribuição ajustada nas observações é invariante a mudanças de localização e escala para a normal e de escala para a exponencial. Para lognormal e Weibull a invariância vale na escala logarítmica. Assim, o bootstrap de dados completos usa parâmetros padronizados e reutiliza a referência por família e tamanho amostral. A semente fixa permite reproduzir o diagnóstico. A simulação supõe tempos contínuos, sem modelar arredondamento.

As suspensões entram na estimação. Como o cadastro não identifica o mecanismo de censura, o motor não atribui p-valor nesses casos. Também retorna inconclusivo para menos de quatro falhas, dados constantes ou calibração inválida, quando há ajuste disponível.

## Validação

Execute `PYTHONPATH=src python -m pytest -s tests/test_ad_bootstrap.py`. Com reliability 0.9.0, gerador NumPy de semente 42, Weibull de forma 3 e escala 300 h, 50 amostras consecutivas por tamanho, ajustando a família Weibull diretamente, os resultados foram os seguintes.

| Falhas | Alertas anteriores | Rejeições bootstrap |
| --- | --- | --- |
| 10 | 50 | 4 |
| 30 | 27 | 1 |
| 100 | 7 | 6 |

O ensaio serve como regressão e não estabelece o nível empírico exato do teste. A suíte também verifica a reestimação das quatro famílias contra a biblioteca e a rejeição de uma amostra bimodal.
