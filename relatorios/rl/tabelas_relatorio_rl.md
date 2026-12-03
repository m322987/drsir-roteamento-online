# Tabelas do relatório de aprendizado por reforço (IA368FF)

## Tabela I. Agentes e seleção no simulador

Escore médio na validação: ΣJ(agente)/ΣJ(regra gulosa), média de 3 sementes (menor é melhor).

| Agente | Arquitetura e treinamento | Escore |
|---|---|---|
| (a) DQN clássica | *afterstate*; 3000 episódios | 1,09 |
| (b) DQN clássica | Q direta; 3000 episódios | 1,07 |
| (c) DQN clássica | *afterstate* + PopArt; 3000 episódios | 1,07 |
| **(d) IPA em linha** | vantagem sobre a regra, rótulos por *rollouts*, δ = 10⁻⁵Z; 80 000 episódios (635 989 estados), até 150 épocas | **0,9999** |
| (d), segunda rodada | iniciada a partir da primeira | 1,0000 |
| Guloso com informação perfeita (oráculo) | conhece a demanda que vai chegar | 0,954 |

(a) a (d): 5 melhores candidatos, 90 % do volume, cargas de 0,8 a 3×, 3 sementes; δ escolhido na validação.

## Tabela II. IPA em linha comparada ao DRSIR original, na emulação

Teste de sinal por hora (a favor–empates–contra; * passa) e número de horas com congestionamento.

| Cenário e carga | Data | Uso máx. | Atraso | Congest. (IPA/DRSIR) |
|---|---|---|---|---|
| B, 2×, 1.ª noite | 26–27/11 | 12-0-0* | 10-1-1* | 0 / 6 |
| B, 2×, 2.ª noite | 30/11 | 12-0-0* | 11-1-0* | 0 / 6 |
| B, 1× | 30/11 | 13-3-0* | 7-6-3 | 0 / 0 |
| A, 1× | 27–28/11 | 8-4-4 | 2-9-5 | 0 / 0 |
| A, 3,5× | 1/12 | 10-1-1* | 10-2-0* | 2 / 6‡ |

B: 12 horas com carga alta e 16 com a carga real. A: 16 horas com a carga real e 12 com carga alta. ‡ Às 12 h, a execução do DRSIR não conta pela regra de saúde (CPU), mas também congestionou: contam 5 de 11 horas.
