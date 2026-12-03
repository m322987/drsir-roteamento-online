# Relatório de aprendizado por reforço (IA368FF): figuras e tabelas

As figuras e tabelas desta pasta são as mesmas do relatório. Os dados são os das noites em `resultados/noites/` e os resultados intermediários em `resultados/intermediarios_demanda_conhecida/c1/`.

| Figura do relatório | Arquivo | O que mostra |
|---|---|---|
| Fig. 1 | `figuras/fig_mdp.png` | A formulação sequencial: as demandas medidas são atribuídas uma a uma |
| Fig. 2 | `figuras/fig_c1_B` | Resultado intermediário: a DQN com a demanda conhecida e o DRSIR, cenário B com a carga real |
| Fig. 3 | `figuras/fig_B2x_noites` | Cenário B com carga alta (2×), duas noites: uso máximo por sentido e atraso nos enlaces de 1,55 Mbit/s |
| Fig. 4 | `figuras/fig_B1x_A35x` | (a) Cenário B com a carga real: uso máximo; (b) cenário A com carga 3,5×: atraso nos enlaces de 1,55 Mbit/s |
| Fig. 5 | `figuras/fig_ipa_guloso` | IPA em linha menos guloso em linha, no uso máximo de cada hora |

As tabelas I e II estão em `tabelas_relatorio_rl.md`.

**Como gerar as figuras 2 a 5** (Python 3 com matplotlib; vale a última execução válida de cada sistema e hora):

```bash
python3 -I relatorios/rl/scripts/figs_rl.py resultados/noites \
    resultados/intermediarios_demanda_conhecida/c1/c1_resultados.md relatorios/rl/figuras
```

A Fig. 1 é um diagrama, sem script.
