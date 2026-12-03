# Roteamento em linha com aprendizado por reforço em SDN, comparado ao DRSIR (GÉANT-23)

Este repositório reúne os experimentos de dois projetos de disciplina do Instituto de Computação da UNICAMP, que partem da mesma base:
- **aprendizado por reforço (IA368FF);**
- **redes.**

Os dois comparam um sistema próprio de roteamento em linha com o **DRSIR** (Casas-Velasco, Caicedo Rendon e da Fonseca, IEEE TNSM, 2022), executado por nós no mesmo emulador, com o mesmo tráfego.

**Estado:** versão de 2 de dezembro de 2026. Contém:
- o código do simulador, do sistema próprio, da emulação e das análises;
- o modelo treinado;
- os dados por execução de cada noite;
- as figuras e tabelas;
- o material do ambiente original do DRSIR, com o crédito à sua autora: os scripts de tráfego, a tabela de matrizes e o lançador do Mininet adaptado.

Uma peça ainda não está aqui: a integração do sistema próprio no controlador do DRSIR. A seção [O que ainda falta](#o-que-ainda-falta) explica.

---

## Sumário

1. [O que é](#1-o-que-é)
2. [A estrutura](#2-a-estrutura)
3. [O ambiente e as versões](#3-o-ambiente-e-as-versões)
4. [A montagem](#4-a-montagem)
5. [Os experimentos](#5-os-experimentos)
6. [Os resultados](#6-os-resultados)
7. [As imagens](#7-as-imagens)
8. [Os limites](#8-os-limites)
9. [As fontes e os créditos](#9-as-fontes-e-os-créditos)
10. [Os direitos](#10-os-direitos)

---

## 1. O que é

**O problema.** Escolher, a cada ciclo, o caminho de cada par origem-destino numa rede SDN: a GÉANT com 23 nós e 37 enlaces, emulada com Mininet, Open vSwitch e o controlador Ryu.

**O DRSIR** usa *deep reinforcement learning*: a cada ~10 s escolhe, para cada par, um entre 20 caminhos candidatos. Usamos o código público dele, com um traslado das aplicações do Ryu para Python 3 (sem mudar o agente).

**O sistema próprio** decide **em linha**, a cada 10 s, com a demanda que o controlador **mede** para cada par. Uma aplicação própria do Ryu conta o tráfego que entra na rede por par. Há duas versões:
- **A voraz em linha (a regra base; no relatório, o guloso em linha).** Uma heurística de projeto próprio. Toma as demandas medidas da maior para a menor e escolhe, para cada uma, entre os 5 melhores dos 20 caminhos do DRSIR, o que menos aumenta o custo da rede. O custo junta a utilização, o atraso M/M/1 e a perda de fluido, com uma penalidade por salto.
- **A IPA em linha.** Uma rede Q que aprende a **vantagem** de cada candidato sobre a regra base, por iteração de políticas aproximada (*approximate policy iteration*). Os rótulos vêm de *rollouts* no simulador. A primeira opção é sempre a da regra base, então só se afasta dela com uma margem.

**Treinar no simulador, testar na emulação.**
- O treinamento e a seleção acontecem em `simulador/` (*flowsim*), um simulador de fluxos calibrado com a emulação. Ele usa as matrizes públicas de tráfego da GÉANT (TOTEM).
- O modelo escolhido vai para o controlador real, sem retreinar.
- O simulador antecipou a emulação com diferenças de 0,006 ou menos no uso máximo (B a 1×) e de 0,035 ou menos (A a 3,5×).

**Os cenários de tráfego** (as mesmas 16 matrizes horárias de 2 de janeiro de 2005 que o artigo do DRSIR usa):
- **A:** o tráfego do artigo do DRSIR. Os clientes iperf3 de cada host começam escalonados e cada fluxo dura 30 s.
- **B:** a matriz completa ao mesmo tempo, todos os fluxos ativos durante toda a janela.
- **Carga alta:** todas as demandas multiplicadas pelo mesmo fator, igual para todos os sistemas: 2× em B e 3,5× em A. O fator foi escolhido por uma regra do simulador fixada antes: a escala em que o caminho mais curto passa da capacidade em 6 das 12 horas.

---

## 2. A estrutura

| Pasta | O que tem |
|---|---|
| `simulador/` | O *flowsim* (versão 0.8): o simulador de fluxos (`flowsim/`), o treinamento, a seleção e os testes (`tools/`). Em `data/`, a tabela das 20 matrizes (`geant23_tm_from_iperf3.csv`), tirada dos scripts de tráfego de Daniela Casas-Velasco. Em `runs/n07/`, a noite de treinamento e seleção: **o modelo da IPA usado na emulação** (`adv_r1_s1/model_ep2.npz`), os modelos e registros das outras sementes e métodos, e o resumo (`RESUMEN.txt`, `seleccion/`) |
| `ferramentas/` | As ferramentas da emulação (versão 2.14): o lançador (`run_drsir.sh`, `run_batch.sh`), a topologia com o tráfego (`geant23_mininet.py`, adaptado do lançador de Daniela Casas-Velasco), as duas mudanças do Ryu (`ryu_lldp_delay_patch.py`, `ryu_user_flags.py`), o sistema em linha no controlador (`online_runner.py`, `policy_runner.py`), a medição por par (`ryu_apps/`), as análises (`analyze_run.py`, `analyze_batch.py`, `night_compare.py`, `measure_check.py`, `loop_check.py`) e os testes sem Mininet (`test_pair_meter.py`, `test_online_loop.py`) |
| `integracao_drsir/` | `traslado_py3.patch`: o traslado das aplicações do Ryu do DRSIR para Python 3, sobre o commit `27a5118`. `own_install.py`: a instalação imediata das rotas no controlador do DRSIR (`INSTALL_NOW=1`), ~1 s depois de medir, em vez de esperar a volta seguinte do controlador (~11 s) |
| `topologia/` | A GÉANT-23: os 37 enlaces com as capacidades (`geant23_enlaces.csv`) e uma topologia avulsa para o Mininet (`geant23_topo.py`), sem tráfego, para provas rápidas |
| `lancadores/` | Os lançadores de tráfego iperf3 (`scriptsTraffic/`): código de Daniela Casas-Velasco, parte original do DRSIR (ver `lancadores/AUTORIA.md`) |
| `noites/` | Os scripts das noites f6b (com o ajuste da partida, `f6c_lote.sh`), f6d, f6dc e f6e. Na f6e, também o resultado esperado no simulador, escrito antes de rodar (`esperado_A35_simulador.csv`) |
| `analise/` | Os scripts de análise e das figuras e tabelas (`figuras_rl_v3.py`, `figuras_c1.py`), as réplicas no simulador e as verificações de cada fase |
| `relatorios/` | `rl/`: as figuras e as tabelas do relatório de aprendizado por reforço (IA368FF), idênticas às do relatório, e o script que gera as figuras 2 a 5 (`scripts/figs_rl.py`). As do relatório de redes entram depois, em `redes/` |
| `resultados/` | Os dados por execução e por hora de cada noite (`noites/`), figuras e tabelas complementares em português, com os mesmos dados (`figuras_v3/`), a reprodução do DRSIR (`reproducao_drsir/`) e os resultados intermediários com a demanda conhecida (`intermediarios_demanda_conhecida/`) |
| `imagens/` | A figura da topologia |

**Organização que os scripts esperam.** Os scripts das noites e o lançador supõem esta organização, a mesma do equipamento onde rodaram:

```text
~/masters/drsir/repo         o repositório do DRSIR (seção 4.2), na rama own-env-py3 (o sistema próprio usa também a drsir-ajustes)
~/masters/drsir/tools        = ferramentas/
~/masters/drsir/flowsim      = simulador/
~/masters/drsir/experiments  as saídas de cada execução
~/masters/originals/ryu_vm_assets/scriptsTraffic   = lancadores/scriptsTraffic/
~/miniforge3/envs/           os ambientes drsir-ryu, drsir-agent e drsir-rl
```

---

## 3. O ambiente e as versões

Tudo rodou num único notebook: Lenovo LOQ 15AHP10, AMD Ryzen 7 com 16 threads, 32 GB de RAM e GPU RTX 5060 de 8 GB. A emulação roda só na CPU e não usa a GPU.

| Peça | Versão |
|---|---|
| Sistema | Ubuntu 24.04.5 LTS |
| Mininet | 2.3.0 (pacote do sistema) |
| Open vSwitch | 3.3.9 (pacote do sistema) |
| iperf3 | 3.6, compilado do código da ESnet, em `/usr/local/bin/iperf3`. A 3.16 do Ubuntu fica em `/usr/bin` e não é usada |
| Ambiente `drsir-ryu` (conda) | Python 3.8, Ryu 4.34, eventlet 0.30.2, networkx 3.1, NumPy 1.24.4, matplotlib 3.7.5, ovs 4.0.0, oslo.config 9.6.1, msgpack 1.1.1, tinyrpc 1.1.7, webob 1.8.11, routes 2.5.1, dnspython 1.16.0. O Ryu foi instalado com setuptools 67.6.1 e `pip install --no-build-isolation ryu==4.34` |
| Ambiente `drsir-agent` (conda) | Python 3.8, TensorFlow 2.2.3 (na CPU), NumPy 1.18.5: o agente do DRSIR |
| Ambiente `drsir-rl` (conda) | Python 3, PyTorch 2.11.0: o simulador, o sistema próprio e as análises. A IPA no controlador só precisa de NumPy |


---

## 4. A montagem

### 4.1 O sistema

```bash
sudo apt install mininet openvswitch-switch
# iperf3 3.6: compilado do código-fonte da ESnet (https://github.com/esnet/iperf, versão 3.6) e instalado em /usr/local/bin
```

Os três ambientes conda, com as versões da seção 3.

### 4.2 O DRSIR, com o traslado para Python 3

O código do DRSIR **não está neste repositório**: o repositório dele não tem licença. Clone-o e aplique o nosso patch:

```bash
git clone https://github.com/danielaCasasv/DRSIR-DRL-routing-approach-for-SDN.git ~/masters/drsir/repo
cd ~/masters/drsir/repo
git checkout 27a5118 -b own-env-py3
git apply /caminho/deste/repositorio/integracao_drsir/traslado_py3.patch
git commit -qam "Traslado das aplicações do Ryu para Python 3"
```

O patch só traslada as aplicações do Ryu para Python 3. O agente e o algoritmo do DRSIR não mudam.

### 4.3 O Ryu

O DRSIR mede o atraso dos enlaces pelo LLDP e lê opções que o Ryu 4.34 não traz. O Ryu do ambiente original do DRSIR tinha duas mudanças, que reproduzimos (crédito: Daniela Casas-Velasco):

```bash
~/miniforge3/envs/drsir-ryu/bin/python ferramentas/ryu_lldp_delay_patch.py --apply   # a mudança 1, no Ryu instalado
# a mudança 2 vai como --user-flags ferramentas/ryu_user_flags.py; o lançador já a passa
```

As duas mudanças:
1. **O atraso no LLDP**, em `ryu/topology/switches.py`:
   - `PortData.__init__` ganha `self.delay = 0`;
   - em `Switches.lldp_packet_in_handler`, antes de `src = self._get_port(...)`, guarda-se em `self.ports[port].delay` o tempo entre o envio do LLDP (`PortData.timestamp`) e a sua chegada.

   O `simple_delay.py` do DRSIR lê esse campo.
2. **As opções do bloco `k_shortest_forwarding`**, registradas em `ryu/flags.py` (entre elas `fanout`, com o padrão 4). O `simple_awareness.py` do DRSIR usa `CONF.fanout`.

### 4.4 A topologia

Os experimentos usam `ferramentas/geant23_mininet.py`, que `run_drsir.sh` chama. Ele foi adaptado do lançador do ambiente original do DRSIR (`GeantTM_Original.py`, de Daniela Casas-Velasco): a mesma topologia, as mesmas capacidades e a mesma sequência de tráfego, em Python 3. O cabeçalho do arquivo lista as mudanças.

Para provas rápidas sem tráfego, `topologia/geant23_topo.py` monta a mesma GÉANT-23 a partir de `topologia/geant23_enlaces.csv`:
- 23 switches com OpenFlow 1.3;
- um host por switch (`10.0.0.i`);
- os 37 enlaces com as suas capacidades (100, 25 e 1,55 Mbit/s) e 1 ms de atraso.

A ordem das linhas define a numeração das portas: mantenha-a.

```bash
sudo mn --custom topologia/geant23_topo.py --topo geant23 --link tc \
        --switch ovsk,protocols=OpenFlow13 --controller remote,ip=127.0.0.1,port=6653
```

### 4.5 As matrizes de tráfego

A tabela usada nos experimentos já está em `simulador/data/geant23_tm_from_iperf3.csv`. Ela foi tirada dos scripts de tráfego de Daniela Casas-Velasco: uma linha por par e por matriz, com a taxa de iperf3.

Ela pode ser regenerada a partir do conjunto público, e o simulador também precisa dele para treinar. As matrizes vêm do conjunto público da GÉANT (TOTEM; Uhlig et al., 2006), em https://totem.info.ucl.ac.be/dataset.html: `traffic-matrices-anonymized-v2.tar.bz2`, com 10 772 matrizes de 15 minutos.

```bash
mkdir -p ~/masters/drsir/data/totem && tar -xjf traffic-matrices-anonymized-v2.tar.bz2 -C ~/masters/drsir/data/totem
cd simulador && python3 -I tools/gerar_matriz_csv.py ~/masters/drsir/data/totem
md5sum data/geant23_tm_from_iperf3.csv   # esperado: 1917df65a7d0a7b6b77e5d1cdd3764be
```

- **Os nomes.** A matriz que o artigo do DRSIR chama `IntraTM-2005-01-02-HH-00` é o arquivo público do mesmo dia na hora (HH + 12) mod 24.
- **A taxa de iperf3** de cada par é o valor da matriz dividido por 100.
- **O treinamento e a validação** do simulador usam o conjunto inteiro, menos o dia 2 de janeiro (o teste) e o dia 9 de janeiro (a validação).

### 4.6 Os scripts de tráfego

Os scripts iperf3 de clientes e servidores de cada matriz e de cada host são parte original do DRSIR: código de Daniela Casas-Velasco, do ambiente em que ela rodou os experimentos do artigo. Estão em `lancadores/scriptsTraffic/`, com a autoria em `lancadores/AUTORIA.md`. O lançador os procura em `~/masters/originals/ryu_vm_assets/scriptsTraffic`:

```bash
mkdir -p ~/masters/originals/ryu_vm_assets
ln -s "$(pwd)/lancadores/scriptsTraffic" ~/masters/originals/ryu_vm_assets/scriptsTraffic
```

- **Para o cenário B e para a carga alta,** `ferramentas/prepare_traffic.py` faz uma cópia dos scripts. Nela multiplica a taxa de cada cliente pela escala e, em B, muda a duração.
- **O lançador faz isso sozinho** com `SCENARIO=B` ou `SCALE=<k>`.

### 4.7 Uma prova mínima

Sem Mininet nem Ryu, só com a biblioteca padrão:

```bash
cd ferramentas && python3 -I test_pair_meter.py   # esperado: "32 de 32 pruebas OK"
```

Na emulação, o DRSIR original (seções 4.1 a 4.6). Primeiro a prova de ~2 minutos, sem tráfego nem agente; depois uma execução completa da hora 09, de ~7 minutos:

```bash
cd ~/masters/drsir/tools && sudo -v
SMOKE=100 ./run_drsir.sh prova IntraTM-2005-01-02-09-00
./run_drsir.sh reproducao_09 IntraTM-2005-01-02-09-00
```

No simulador, com o ambiente `drsir-rl` e o `SDNapps_proac` do repositório do DRSIR:

```bash
cd simulador
python3 -I tools/test_online.py ~/masters/drsir/repo/SDNapps_proac data/geant23_tm_from_iperf3.csv ~/masters/drsir/data/totem
python3 -I tools/test_adv.py    ~/masters/drsir/repo/SDNapps_proac data/geant23_tm_from_iperf3.csv ~/masters/drsir/data/totem
```

### O que ainda falta

**A integração do sistema próprio no controlador do DRSIR** ainda não está aqui. São as mudanças em `simple_monitor.py` e `DRL_paths_threading.py` que acionam `own_install.py`, a medição completa e as regras sem expiração. Hoje estão na mesma rama (`drsir-ajustes`) que **uma versão do DRSIR com ajustes de implementação**, usada em algumas noites, e serão publicadas junto com ela.

Também entram então os scripts dessas noites (f3c, f3d, f5 e a primeira noite de carga alta). Até lá, a emulação do DRSIR original roda com este repositório; a do sistema próprio precisa dessa rama.

---

## 5. Os experimentos

Cada execução de emulação dura de 5 a 8 minutos. As noites rodaram com o notebook ligado ao carregador e sem treinar nada ao mesmo tempo.

| Experimento | O que mede | Código | Resultados |
|---|---|---|---|
| **A reprodução do DRSIR** | O DRSIR, como publicado, nas 16 horas (cenário A) | `ferramentas/run_batch.sh` com `REPO_BRANCH=own-env-py3`; análise com `analyze_batch.py` e `paper_metrics.py` | `resultados/reproducao_drsir/` |
| **Intermediários com a demanda conhecida** | Uma primeira formulação, a DQN com a demanda conhecida (no código, "DQN v1"), contra o DRSIR | `simulador/tools/train_dqn.py`, `ferramentas/run_campaign_c1.sh`; a Fig. 2 do relatório com `relatorios/rl/scripts/figs_rl.py`, e figuras de trabalho com `analise/figuras_c1.py` | `resultados/intermediarios_demanda_conhecida/c1/` |
| **Treinamento e seleção no simulador** | A IPA, a DQN clássica, a regra base e o guloso com informação perfeita (oráculo), na validação e no teste | `simulador/tools/gen_adv.py`, `train_adv.py`, `compare_online.py`; a noite inteira com `simulador/tools/run_night_07.sh` | `simulador/runs/n07/` |
| **B a 2× (duas noites)** | IPA, voraz, DRSIR, caminho mais curto e caminho por capacidade, 12 horas | `noites/f6dc/` (a segunda; os scripts da primeira entram com a rama `drsir-ajustes`) | `resultados/noites/f6_analisis_v2.12/`, `resultados/noites/f6dc_analisis/B2/` |
| **O ajuste da partida** | O primeiro ciclo, com a janela de medição incompleta | `noites/f6b/f6c_lote.sh`, `analise/t81_*.py` | `resultados/noites/f6c_analisis/` |
| **B e A a 1×** | IPA contra DRSIR, 16 horas | `noites/f6b/f6b_noche.sh` | `resultados/noites/f6b_analisis/` |
| **B a 1× e B a 2× (repetição)** | IPA contra DRSIR, com a instalação de regras sem expiração | `noites/f6d/f6d_noche.sh`, `noites/f6dc/f6dc_continuar.sh` | `resultados/noites/f6d_analisis/`, `resultados/noites/f6dc_analisis/` |
| **A a 3,5×** | IPA, voraz e DRSIR, 12 horas | `noites/f6e/f6e_noche.sh`; a regra de A em `noites/f6e/a_compare.py`; a réplica com a mesma demanda em `analise/f6e_replay.py` | `resultados/noites/f6e_analisis/` |

**Como uma noite roda.**
1. O script confere as versões, os md5 do modelo e das ferramentas, o carregador e o espaço em disco.
2. Faz uma prova de ~2 minutos.
3. Roda as execuções, alternando a ordem dos sistemas em cada hora.
4. Repete uma vez a que falhar.
5. Analisa tudo e empacota os resultados.

Por exemplo, com `sudo -v` antes:

```bash
HASTA=08:00 nohup bash noites/f6e/f6e_noche.sh > ~/masters/drsir/experiments/f6e_noche.log 2>&1 < /dev/null &
```

**Uma execução avulsa do sistema próprio** (com a rama `drsir-ajustes`; ver [O que ainda falta](#o-que-ainda-falta)):

```bash
cd ~/masters/drsir/tools
SCENARIO=B SCALE=2 MEASURE=1 INSTALL_NOW=1 POLICY=ipa MODEL=~/masters/drsir/flowsim/runs/n07/adv_r1_s1/model_ep2.npz \
  REPO_BRANCH=drsir-ajustes AJUSTE_INSTALL=dir ./run_drsir.sh teste_ipa IntraTM-2005-01-02-09-00
```

`POLICY=online` roda a voraz em linha e `POLICY=drsir` roda o DRSIR. O md5 do modelo da IPA é `6e25908aa0e4087c31196edb3e5439c4`.

**As medidas.**
- **Uso máximo:** o do enlace mais carregado, por sentido. Em A com carga alta (3,5×), ponderado pelo tempo em que cada roteamento esteve em vigor, numa janela de 20 a 135 s, como fixado antes de rodar. Em A a 1×, cada rodada com os caminhos vigentes no seu início, como fixado antes daquela noite.
- **Congestionamento:** a mediana do atraso máximo medido pelo Ryu nos quatro enlaces de 1,55 Mbit/s acima de 5 ms.
- **Atraso:** a média do Ryu nos enlaces, como no artigo do DRSIR. **Perda:** a do iperf3.
- **Comparação:** cada critério foi fixado antes de rodar, junto com o resultado esperado no simulador. Cada hora conta como uma réplica; o resultado é "melhor-igual-pior" nas horas, com teste de sinal (passa com 12 de 16 horas, P = 0,038, ou com 10 de 12, P = 0,019).

---

## 6. Os resultados

**Frente ao DRSIR executado por nós na mesma sessão** (uso máximo; uma execução por sistema e hora; as horas como réplicas, com teste de sinal):

| Cenário | Uso máximo, IPA contra DRSIR | Congestionamento |
|---|---|---|
| **B a 1×** (30/11) | 13-3-0, passa | Nenhum dos dois se congestiona |
| **B a 2×** (duas noites) | 12-0-0 nas duas, passa | A IPA em 0 horas, o DRSIR em 6 (as mesmas nas duas noites): **evita o congestionamento que o DRSIR forma em algumas horas** |
| **A a 1×** (27–28/11) | 8-4-4: misto | Nenhum dos dois se congestiona |
| **A a 3,5×** (01/12) | 10-1-1, passa; atraso 10-2-0, passa | A IPA em 2 horas, o DRSIR em 6: **reduz o congestionamento, não o evita** |

**A regra gulosa que serve de base à IPA obtém o mesmo resultado.** Nos cenários testados, o aprendizado não acrescentou ganho mensurável sobre ela:
- frente ao DRSIR, a voraz em linha dá os mesmos sinais que a IPA nas noites em que as duas rodaram;
- com a mesma demanda medida, as duas decidem igual em 10 de 12 horas [simulador];
- a IPA se afasta da regra em 0,01 a 3,3 % das suas decisões.

**No simulador** [simulador]:
- a IPA fica a 0,9999 da regra base;
- a DQN clássica fica de 7 a 9 % pior em média (de 6 a 11 % entre sementes), porque as diferenças entre candidatos são menores que o erro das suas estimativas;
- o guloso com informação perfeita (oráculo), que conhece a matriz seguinte, ganha 4,6 % na validação e 6,9 % no teste, quase tudo em poucos intervalos de carga muito alta. Isso mede quanto vale saber antes o que chega; não é o teto;
- reagir em ~1 s em vez de ~11 s pesa mais que o método de aprendizado.

**Os arquivos de cada noite** (`resultados/noites/<fase>_analisis/`):
- `per_run.csv`: uma linha por execução;
- `per_hour.csv`: uma linha por sistema e hora;
- `noche_por_corrida.csv` e `noche_resumen.txt`: a comparação por hora e o teste de sinal.

**As figuras e tabelas do relatório de aprendizado por reforço** estão em `relatorios/rl/`, em PNG e PDF, com as Tabelas I e II (`tabelas_relatorio_rl.md`). As figuras 2 a 5 saem dos CSV deste repositório:

```bash
python3 -I relatorios/rl/scripts/figs_rl.py resultados/noites \
    resultados/intermediarios_demanda_conhecida/c1/c1_resultados.md relatorios/rl/figuras
```

**As figuras complementares,** com os mesmos dados, estão em `resultados/figuras_v3/`: PNG, PDF e o CSV de cada figura, e as tabelas em Markdown e LaTeX.
- São geradas por `analise/figuras_rl_v3.py` a partir dos CSV das noites.
- As medidas rotuladas "pós-hoc" também precisam das execuções brutas, que não estão aqui pelo tamanho.
- O comando completo fica no cabeçalho do script.

---

## 7. As imagens

**A topologia GÉANT-23:**

![GÉANT-23](imagens/topologia_geant23.png)

**O sistema em linha no controlador:**

```mermaid
flowchart LR
    subgraph Mininet["Mininet + Open vSwitch (GÉANT-23)"]
        H["hosts com iperf3"] --> S["switches"]
    end
    S -- "contadores por par, a cada 10 s" --> M["pair_meter (aplicação Ryu)"]
    M -- "demanda medida por par" --> R["online_runner.py: voraz ou IPA"]
    R -- "caminho de cada par (5 candidatos dos 20 do DRSIR)" --> I["own_install.py: instala ~1 s depois"]
    I -- "regras OpenFlow" --> S
```

**As figuras do relatório de aprendizado por reforço** (`relatorios/rl/figuras/`):

| | |
|---|---|
| ![Fig. 1](relatorios/rl/figuras/fig_mdp.png) | ![Fig. 2](relatorios/rl/figuras/fig_c1_B.png) |
| Fig. 1. A formulação sequencial: as demandas medidas são atribuídas uma a uma | Fig. 2. Resultado intermediário: a DQN com a demanda conhecida e o DRSIR, cenário B com a carga real |
| ![Fig. 3](relatorios/rl/figuras/fig_B2x_noites.png) | ![Fig. 4](relatorios/rl/figuras/fig_B1x_A35x.png) |
| Fig. 3. Cenário B com carga alta (2×), duas noites: uso máximo por sentido e atraso nos enlaces de 1,55 Mbit/s | Fig. 4. (a) Cenário B com a carga real: uso máximo; (b) cenário A com carga 3,5×: atraso nos enlaces de 1,55 Mbit/s |
| ![Fig. 5](relatorios/rl/figuras/fig_ipa_guloso.png) | |
| Fig. 5. IPA em linha menos guloso em linha, no uso máximo de cada hora | |

As figuras de `resultados/figuras_v3/` são figuras complementares, com os mesmos dados.

---

## 8. Os limites

- **Uma execução por sistema e hora.** As horas funcionam como réplicas, com teste de sinal. Não há intervalos de confiança por hora.
- **Um único computador** (seção 3). Com congestionamento, o iperf3 perde alguns clientes pela conexão de controle; a perda medida é uma cota inferior.
- **Os ganhos valem frente ao DRSIR executado por nós,** neste ambiente. Os números não se comparam com os do artigo do DRSIR.
- **As medidas de A com carga alta** usam uma regra própria (janela de 20 a 135 s, ponderada pelo tempo), fixada antes de rodar.
- **Os números do simulador** aparecem sempre rotulados como tais.

---

## 9. As fontes e os créditos

- **O DRSIR.** D. M. Casas-Velasco, O. M. Caicedo Rendon e N. L. S. da Fonseca, "DRSIR: A Deep Reinforcement Learning Approach for Routing in Software-Defined Networking", *IEEE Transactions on Network and Service Management*, 19(4), 2022. DOI: [10.1109/TNSM.2021.3132491](https://doi.org/10.1109/TNSM.2021.3132491).
- **O repositório do DRSIR.** https://github.com/danielaCasasv/DRSIR-DRL-routing-approach-for-SDN, commit `27a5118`.
- **As matrizes da GÉANT.** S. Uhlig, B. Quoitin, S. Balon e J. Lepropre, "Providing public intradomain traffic matrices to the research community", *ACM SIGCOMM Computer Communication Review*, 36(1), 2006. DOI: [10.1145/1111322.1111341](https://doi.org/10.1145/1111322.1111341). O conjunto está em https://totem.info.ucl.ac.be/dataset.html.

**Código de Daniela Casas-Velasco,** autora do DRSIR, parte original do DRSIR: do ambiente em que ela rodou os experimentos do artigo. Está aqui com o crédito a ela:
- os lançadores de tráfego iperf3 (`lancadores/scriptsTraffic/`, sem mudanças; autoria em `lancadores/AUTORIA.md`);
- a tabela de matrizes tirada deles (`simulador/data/geant23_tm_from_iperf3.csv`);
- o lançador do Mininet com a topologia e a sequência de tráfego, adaptado para Python 3 (`ferramentas/geant23_mininet.py`, a partir de `GeantTM_Original.py`);
- as duas mudanças do Ryu, reproduzidas (`ferramentas/ryu_lldp_delay_patch.py`, `ferramentas/ryu_user_flags.py`).

O código do DRSIR e o do Ryu não estão neste repositório; só os nossos patches sobre eles.

---

## 10. Os direitos

Este repositório é público temporariamente, para a avaliação das disciplinas. **Ele não tem licença aberta: todos os direitos reservados.**
- O código pode ser lido e executado aqui para a avaliação.
- Para reutilizá-lo, fale com o autor: Manuel Alejandro Rosero Mamian, Instituto de Computação da UNICAMP.
- O material de terceiros (seção 9) segue com os seus autores.
