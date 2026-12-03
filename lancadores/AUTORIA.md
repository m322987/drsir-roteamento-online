# Autoria

**Os scripts desta pasta (`scriptsTraffic/`) são de Daniela Casas-Velasco,** autora do DRSIR. Fazem parte do ambiente original em que ela rodou os experimentos do artigo:

> D. M. Casas-Velasco, O. M. Caicedo Rendon e N. L. S. da Fonseca, "DRSIR: A Deep Reinforcement Learning Approach for Routing in Software-Defined Networking", *IEEE Transactions on Network and Service Management*, 19(4), 2022. DOI: 10.1109/TNSM.2021.3132491.

São os lançadores do tráfego iperf3:
- uma pasta por matriz (`IntraTM-2005-01-02-HH-00/`);
- em cada uma, os scripts dos clientes e dos servidores de cada host (`Clients/`, `Servers/`).

Estão aqui sem mudanças, com o crédito à autora, só para que os experimentos deste repositório possam ser repetidos.

**Licença.** O repositório público do DRSIR (https://github.com/danielaCasasv/DRSIR-DRL-routing-approach-for-SDN) não declara licença. Este material não é coberto pelos direitos do resto deste repositório (seção 10 do README) e continua sendo da autora.

**Uso.** O lançador (`ferramentas/run_drsir.sh`) procura estes scripts em `~/masters/originals/ryu_vm_assets/scriptsTraffic` (seção 4.6 do README).
