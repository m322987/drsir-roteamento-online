# Tabelas para o relatório final de RL (IA368FF)

Versão 3, gerada por `figuras_rl_v3.py` em 01/12/2026, a partir das saídas de `night_compare.py` e de `a_compare.py` (medidas fixadas antes) e das execuções brutas (o que está marcado como pós-hoc).

**Tabela 1.** Carga alta (2×, cenário B), 1ª noite (26-27/11): utilização máxima por sentido, mediana das rodadas de 20 a 270 s

| Hora | IPA em linha | guloso em linha | caminho por capacidade | caminho mais curto | DRSIR original | DRSIR com ajustes¹ |
|---|---|---|---|---|---|---|
| 05 | 0,496 | 0,495 | 0,611 | 0,850 | 0,851 | 0,853 |
| 07 | 0,543 | 0,542 | 0,626 | 1,138* | 1,143* | 1,145* |
| 08 | 0,599 | 0,598 | 0,627 | 0,968 | 0,972* | 1,071* |
| 09 | 0,607 | 0,605 | 0,632 | 1,106* | 1,114* | 1,114* |
| 10 | 0,659 | 0,657 | 0,665 | 0,996* | 1,010* | 1,017* |
| 11 | 0,679 | 0,679 | 0,698 | 0,894 | 0,893 | 1,109* |
| 12 | 0,804 | 0,809 | 0,861 | 1,184* | 1,192* | 1,215* |
| 13 | 0,846 | 0,850 | 0,910 | 1,220* | 1,225* | 1,261* |
| 15 | 0,675 | 0,673 | 0,725 | 0,826 | 0,827 | 0,874* |
| 17 | 0,661 | 0,661 | 0,661† | 0,825 | 0,828 | 0,831* |
| 19 | 0,519 | 0,518 | 0,671 | 0,678 | 0,681 | 0,685 |
| 21 | 0,610 | 0,610 | 0,612 | 0,620 | 0,621 | 0,623 |
| horas com congestionamento | 0 de 12 | 0 de 12 | 0 de 12 | 5 de 12 | 6 de 12 | 9 de 12 |

¹ Uma versão do DRSIR com ajustes de implementação.  
* Hora com congestionamento: a mediana do atraso nos enlaces de 1,55 Mbit/s passa de 5 ms.  
† Não conta pela regra de saúde (CPU alheia à execução); o teste de sinal conta essa hora como empate.  
Uma execução por sistema e hora; as 12 horas são as réplicas.  


**Tabela 2.** Carga alta (2×, cenário B): a repetição. IPA em linha e DRSIR original na 1ª noite (26-27/11) e na 2ª (30/11)

| Hora | IPA em linha, 1ª noite | IPA em linha, 2ª noite | DRSIR original, 1ª noite | DRSIR original, 2ª noite |
|---|---|---|---|---|
| 05 | 0,496 | 0,494 | 0,851 | 0,852 |
| 07 | 0,543 | 0,543 | 1,143* | 1,148* |
| 08 | 0,599 | 0,596 | 0,972* | 0,969* |
| 09 | 0,607 | 0,606 | 1,114* | 1,112* |
| 10 | 0,659 | 0,654 | 1,010* | 1,000* |
| 11 | 0,679 | 0,682 | 0,893 | 0,894 |
| 12 | 0,804 | 0,805 | 1,192* | 1,190* |
| 13 | 0,846 | 0,847 | 1,225* | 1,229* |
| 15 | 0,675 | 0,674 | 0,827 | 0,830 |
| 17 | 0,661 | 0,660 | 0,828 | 0,828 |
| 19 | 0,519 | 0,518 | 0,681 | 0,681 |
| 21 | 0,610 | 0,477 | 0,621 | 0,621 |
| horas com congestionamento | 0 de 12 | 0 de 12 | 6 de 12 | 6 de 12 |

Utilização máxima por sentido, mediana das rodadas de 20 a 270 s. * Hora com congestionamento, como na Tabela 1.  
2ª noite: só os dois sistemas, alternados hora a hora; as horas 19 e 21 rodaram na continuação da manhã, com as duas execuções de cada hora na mesma sessão e uma âncora que repetiu a da noite (atraso +0,011 ms). Às 19 h conta a IPA da continuação (0,518); a da noite deu 0,518.  
Entre as noites, o DRSIR original difere 0,010 ou menos e congestiona nas mesmas 6 horas; a IPA difere 0,005 ou menos, exceto às 21 h: a 2ª noite já usa o ajuste da partida (Tabela 7), com o qual a IPA deu 0,482 na verificação de 27/11.  
Duas execuções por sistema e hora, em noites diferentes; cada noite tem seu teste de sinal (Tabela 3).  


**Tabela 3.** Carga alta: testes de sinal por hora (12 horas; passa com 10 ou mais a favor, P = 0,019)

| Comparação | Utilização máxima | Congestionamento | Perda (iperf3) | Atraso |
|---|---|---|---|---|
| 1ª noite: IPA em linha × DRSIR original | 12-0-0 (passa) | 6-6-0 | 7-5-0 | 10-1-1 (passa) |
| 1ª noite: IPA em linha × DRSIR com ajustes¹ | 12-0-0 (passa) | 9-3-0 | 11-1-0 (passa) | 12-0-0 (passa) |
| 1ª noite: IPA em linha × caminho mais curto | 12-0-0 (passa) | 5-7-0 | 2-10-0 | 8-4-0 |
| 1ª noite: IPA em linha × caminho por capacidade | 10-2-0 (passa) | 0-12-0 | 0-12-0 | 5-7-0 |
| 1ª noite: guloso em linha × DRSIR original | 12-0-0 (passa) | 6-6-0 | 7-5-0 | 10-2-0 (passa) |
| 1ª noite: guloso em linha × DRSIR com ajustes¹ | 12-0-0 (passa) | 9-3-0 | 11-1-0 (passa) | 12-0-0 (passa) |
| 1ª noite: guloso em linha × caminho mais curto | 12-0-0 (passa) | 5-7-0 | 2-10-0 | 7-5-0 |
| 1ª noite: guloso em linha × caminho por capacidade | 10-2-0 (passa) | 0-12-0 | 0-12-0 | 6-6-0 |
| 2ª noite: IPA em linha × DRSIR original | 12-0-0 (passa) | 6-6-0 | 7-5-0 | 11-1-0 (passa) |

Horas a favor-empate-contra. Tolerâncias fixadas antes: 0,005 na utilização, 0,05 ms no atraso e 0,001 ponto percentual na perda. No congestionamento, a favor quando a referência congestiona e o sistema próprio não.  
¹ Uma versão do DRSIR com ajustes de implementação.  
Na 1ª noite, a única hora contra (atraso da IPA × DRSIR original, às 21 h) é de 0,051 ms; o guloso em linha, com o mesmo roteamento da IPA, teve o mesmo atraso do DRSIR. Na 2ª noite, o empate no atraso é às 19 h (0,01 ms).  


**Tabela 4.** Cenário B a 1× (carga real), 30/11: utilização máxima por sentido na emulação e no simulador

| Hora | IPA em linha | DRSIR original | IPA em linha (simulador) | caminho mais curto (simulador) | pico da IPA | pico do DRSIR |
|---|---|---|---|---|---|---|
| 00 | 0,297 | 0,304 | 0,302 | 0,303 | 0,314 | 0,368 |
| 01 | 0,279 | 0,285 | 0,284 | 0,284 | 0,294 | 0,322 |
| 03 | 0,261 | 0,265 | 0,265 | 0,265 | 0,274 | 0,351 |
| 05 | 0,278 | 0,425 | 0,282 | 0,424 | 0,302 | 0,438 |
| 07 | 0,311 | 0,570 | 0,315 | 0,567 | 0,326 | 0,641 |
| 08 | 0,310 | 0,482 | 0,315 | 0,480 | 0,327 | 0,660 |
| 09 | 0,313 | 0,554 | 0,318 | 0,551 | 0,331 | 0,731 |
| 10 | 0,328 | 0,499 | 0,333 | 0,497 | 0,346 | 0,762 |
| 11 | 0,346 | 0,447 | 0,351 | 0,445 | 0,363 | 0,744 |
| 12 | 0,419 | 0,592 | 0,423 | 0,589 | 0,447 | 0,798 |
| 13 | 0,429 | 0,611 | 0,434 | 0,608 | 0,454 | 0,882 |
| 15 | 0,339 | 0,414 | 0,343 | 0,411 | 0,363 | 0,655 |
| 17 | 0,330 | 0,413 | 0,334 | 0,411 | 0,347 | 0,615 |
| 19 | 0,334 | 0,339 | 0,339 | 0,339 | 0,351 | 0,361 |
| 21 | 0,306 | 0,310 | 0,309 | 0,310 | 0,320 | 0,455 |
| 23 | 0,299 | 0,304 | 0,303 | 0,303 | 0,314 | 0,317 |

Emulação: mediana das rodadas de 20 a 270 s; pico: a rodada mais carregada; nenhuma rodada passou de 1. O simulador foi calculado antes; o caminho mais curto é a referência do DRSIR original no simulador.  
Todas as execuções contam: com a correção na instalação de regras do sistema próprio (as regras não expiram por inatividade), todos os clientes de iperf3 completaram. Na primeira execução (27-28/11), 6 execuções da IPA não contaram porque 1 ou 2 clientes de fluxos ínfimos (0,0 kbit/s) perderam a conexão de controle no fim; ela está na Tabela 6.  
Entre as duas execuções, a IPA difere 0,002 ou menos em 15 horas; às 12 h, 0,008, porque em 27-28/11 mudou 85 pares no meio da execução e em 30/11 não mudou nenhum. O DRSIR original difere 0,0015 ou menos.  
Nenhum dos dois sistemas congestionou em nenhuma hora pela medida fixada antes. A IPA não perdeu pacotes; o DRSIR original perdeu 1 pacote em 5 horas, abaixo da tolerância.  


**Tabela 5.** Cenário A a 1× (o tráfego do artigo), 27-28/11: utilização máxima por sentido, IPA em linha / DRSIR original

| Hora | Mediana (fixada antes) | Mediana ponderada (pós-hoc) | Média (pós-hoc) | Pico |
|---|---|---|---|---|
| 00 | 0,153 / 0,149 | 0,153 / 0,149 | 0,126 / 0,133 | 0,302 / 0,299 |
| 01 | 0,133 / 0,137 | 0,133 / 0,137 | 0,120 / 0,127 | 0,285 / 0,281 |
| 03 | 0,163 / 0,161 | 0,162 / 0,161 | 0,131 / 0,134 | 0,266 / 0,262 |
| 05 | 0,182 / 0,197 | 0,182 / 0,213 | 0,153 / 0,165 | 0,284 / 0,280 |
| 07 | 0,230 / 0,256 | 0,229 / 0,250 | 0,177 / 0,208 | 0,316 / 0,374 |
| 08 | 0,182 / 0,265 | 0,181 / 0,265 | 0,170 / 0,211 | 0,320 / 0,381 |
| 09 | 0,223 / 0,289 | 0,217 / 0,289 | 0,186 / 0,220 | 0,319 / 0,399 |
| 10 | 0,268 / 0,282 | 0,268 / 0,282 | 0,202 / 0,215 | 0,332 / 0,329 |
| 11 | 0,275 / 0,279 | 0,275 / 0,278 | 0,211 / 0,233 | 0,342 / 0,467 |
| 12 | 0,306 / 0,337 | 0,287 / 0,330 | 0,237 / 0,354 | 0,411 / 1,376 |
| 13 | 0,305 / 0,326 | 0,269 / 0,326 | 0,240 / 0,268 | 0,444 / 0,486 |
| 15 | 0,263 / 0,255 | 0,257 / 0,228 | 0,198 / 0,204 | 0,320 / 0,338 |
| 17 | 0,258 / 0,252 | 0,249 / 0,252 | 0,203 / 0,211 | 0,330 / 0,347 |
| 19 | 0,209 / 0,191 | 0,193 / 0,191 | 0,176 / 0,179 | 0,339 / 0,351 |
| 21 | 0,197 / 0,175 | 0,174 / 0,175 | 0,157 / 0,172 | 0,309 / 0,390 |
| 23 | 0,159 / 0,164 | 0,142 / 0,157 | 0,132 / 0,148 | 0,303 / 0,300 |

Rodadas de 10 s de 20 a 270 s; em A, o tráfego dura ~170 s e a mediana cai na descida do tráfego.  
Mediana ponderada: cada roteamento pesa a fração da rodada em que esteve em vigor. A medida fixada antes avalia cada rodada com os caminhos do seu início, e a IPA instala ~0,8 s depois: em A, onde ela muda em quase todo ciclo, cada rodada fica com a decisão anterior.  
Os valores pós-hoc foram recalculados dos dados brutos; para o DRSIR, podem diferir ~0,01 de um recálculo na máquina de origem.  


**Tabela 6.** Carga real (1×): testes de sinal, IPA em linha × DRSIR original (16 horas; passa com 12 ou mais a favor, P = 0,038)

| Cenário e leitura | Utilização máxima | Congestionamento | Perda (iperf3) | Atraso |
|---|---|---|---|---|
| B, 30/11 (com a correção): medida fixada antes | 13-3-0 (passa) | 0-16-0 | 0-16-0 | 7-6-3 |
| B, 27-28/11 (primeira execução): regra de saúde | 9-7-0 | 0-16-0 | 0-16-0 | 3-12-1 |
| B, 27-28/11: contando as 6 execuções que não contam | 13-3-0 (passa) | 0-16-0 | 0-16-0 | 6-7-3 |
| A, 27-28/11: medida fixada antes | 8-4-4 | 0-16-0 | 0-16-0 | 2-9-5 |
| A, 27-28/11: mediana ponderada (pós-hoc) | 8-7-1 | — | — | — |

Horas a favor-empate-contra, com as tolerâncias da Tabela 3. Em B, a execução que vale é a de 30/11, como ficou escrito antes de rodá-la; a de 27-28/11 fica como primeira execução.  
Em B, as horas da noite (19 a 03 h) se decidem por milésimos: o simulador previa empate nas 6 horas em que o enlace 11→10 é o mais carregado com qualquer roteamento.  
No atraso de B, as 3 horas contra (07, 10 e 13 h) são de 0,07 a 0,12 ms, dentro da variação da própria medida: a IPA, com o mesmo roteamento, variou até 0,10 ms entre 27-28/11 e 30/11.  


**Tabela 7.** Ajuste da partida: a primeira janela com tráfego não decide (cenário B a 2×, verificação de 27/11)

| Sistema | Hora | Sem o ajuste: mudanças (pares) | Utilização | Com o ajuste: mudanças (pares) | Utilização |
|---|---|---|---|---|---|
| guloso em linha (regra base) | 11 | ciclo 1 (101), ciclo 3 (57) | 0,679 | ciclo 2 (79) | 0,680 |
| guloso em linha (regra base) | 17 | ciclo 1 (91) | 0,661 | ciclo 2 (73) | 0,661 |
| guloso em linha (regra base) | 21 | ciclo 1 (84) | 0,610 | ciclo 2 (79) | 0,477 |
| IPA em linha | 11 | ciclo 1 (101), ciclo 3 (60) | 0,679 | ciclo 2 (79) | 0,683 |
| IPA em linha | 17 | ciclo 1 (82) | 0,661 | ciclo 2 (74) | 0,661 |
| IPA em linha | 21 | ciclo 1 (82) | 0,610 | ciclo 2 (79) | 0,482 |

Sem o ajuste: a 1ª noite de carga alta. O ciclo 1 decide ~7 s depois do lançamento dos clientes, com ~40 % da demanda, e o limiar de estabilidade de 1 % trava a correção (às 17 e 21 h a decisão do ciclo 1 ficou até o fim). A 2ª noite e B a 1× de 30/11 já usam o ajuste.  
Utilização: máxima por sentido, mediana das rodadas de 20 a 270 s. Uma execução por sistema e hora.  


**Tabela 8.** Cenário A com carga alta (3,5×), 01/12: utilização máxima por sentido, mediana ponderada das rodadas de 20 a 135 s

| Hora | IPA em linha | guloso em linha | DRSIR original | Perda (%): IPA / DRSIR | Atraso (ms): IPA / DRSIR |
|---|---|---|---|---|---|
| 05 | 0,664 | 0,644 | 0,738 | 0,00 / 0,00 | 1,8 / 1,8 |
| 07 | 0,804 | 0,794 | 0,951 | 0,38 / 0,58 | 2,5 / 5,5 |
| 08 | 0,819 | 0,823 | 0,968 | 0,59 / 0,80 | 2,4 / 5,5 |
| 09 | 0,822 | 0,814 | 1,050 | 0,63 / 0,81 | 2,5 / 5,4 |
| 10 | 0,953 | 0,956 | 1,137* | 0,40 / 1,27 | 3,8 / 15,7 |
| 11 | 0,978 | 0,982 | 0,885* | 0,44 / 1,10 | 8,5 / 11,4 |
| 12 | 1,128* | 1,104* | 1,247*† | 0,57 / 0,20† | 15,7 / 21,7† |
| 13 | 1,115* | 1,114* | 1,171* | 0,58 / 0,57 | 13,1 / 14,0 |
| 15 | 0,951 | 0,948 | 1,029* | 0,38 / 0,68 | 5,0 / 10,3 |
| 17 | 1,001 | 1,005 | 1,074* | 0,39 / 2,56 | 6,8 / 11,0 |
| 19 | 0,724 | 0,710 | 0,868 | 0,55 / 1,26 | 2,4 / 2,6 |
| 21 | 0,726 | 0,725 | 0,831 | 0,19 / 0,58 | 2,1 / 2,5 |
| horas com congestionamento | 2 de 12 | 2 de 12 | 5 de 11 |  |  |

Regra do cenário A, fixada antes de rodar: rodadas de 20 a 135 s (em A, o tráfego vai de ~5 a ~140 s); em cada rodada, cada roteamento pesa o tempo em que esteve em vigor. A leitura do cenário B (os caminhos do início da rodada) está na Tabela 9.  
* Hora com congestionamento: a mediana do atraso nos enlaces de 1,55 Mbit/s, nas fotos da mesma janela, passa de 5 ms.  
† Não conta pela regra de saúde (CPU média durante o tráfego de 11,6 %, com limite de 10 % em A); o teste de sinal conta essa hora como empate.  
Às 11 h, o DRSIR troca de caminhos a cada volta entre rotas com gargalos diferentes: na média da rodada, sua utilização máxima cai (0,885), mas ele congestiona (256 ms) e perde 2,5 vezes mais pacotes que a IPA.  
Perda de iperf3 sobre os clientes que completaram. O DRSIR teve mais clientes incompletos (48 de 72, contra 8 da IPA), então sua perda é um limite inferior. Atraso: o da Fig. 4.  
Uma execução por sistema e hora; as 12 horas são as réplicas.  


**Tabela 9.** Cenário A com carga alta (3,5×): testes de sinal por hora (12 horas; passa com 10 ou mais a favor, P = 0,019)

| Comparação | Utilização (fixada antes) | Utilização (leitura de B) | Congestionamento | Perda (iperf3) | Atraso |
|---|---|---|---|---|---|
| IPA em linha × DRSIR original | 10-1-1 (passa) | 9-2-1 | 4-8-0 | 9-2-1 | 10-2-0 (passa) |
| guloso em linha × DRSIR original | 10-1-1 (passa) | 9-2-1 | 4-8-0 | 9-2-1 | 10-1-1 (passa) |
| IPA em linha × guloso em linha | 0-7-5 | 2-9-1 | 0-12-0 | 7-3-2 | 3-3-6 |

Horas a favor-empate-contra, com as tolerâncias da Tabela 3. A hora das 12 h conta como empate nas comparações com o DRSIR (Tabela 8, †).  
Utilização fixada antes: a mediana ponderada da Tabela 8. Leitura de B: cada rodada com os caminhos do seu início; em A, onde os sistemas mudam de caminho quase a cada ciclo, ela fica com a decisão anterior. Informada ao lado, não decide.  
IPA × guloso: com a mesma demanda medida, os dois decidem igual em 10 das 12 horas (simulador, pós-hoc); na emulação, as diferenças vêm de a demanda variar entre execuções (até 0,024 para o mesmo guloso).  

