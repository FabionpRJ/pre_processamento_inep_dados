# Changelog

## [1.0.0] — 2026-12-18

Primeira versão entregue ao INEP.

- Gera, a partir do dicionário de variáveis do Censo Escolar (obrigatório) e,
  opcionalmente, do Caderno de Conceitos e dos questionários, os JSONs de
  importação do World Bank Metadata Editor, o glossário `censo.html` e o
  relatório de casamento.
- Interface Streamlit (`app.py`) e linha de comando (`python -m censo_etl`):
  reconhecimento do pacote antes de processar, geração dos metadados e
  ferramentas avulsas de `.sav`.
- Identifica insumos, abas e tabelas sem depender da convenção de nomes do
  INEP; aceita os pacotes de 2022 a 2025.
- Saída na convenção do INEP (`ceb<ano>_…`), com o ano do dicionário e o nome
  da tabela tirado da aba.

A história de cada mudança, com diagnóstico e medições, está em
[docs/historico.md](docs/historico.md); as decisões de domínio, em
[docs/decisoes.md](docs/decisoes.md). O sucessor é o
[ETL_2.0](https://github.com/FabionpRJ/ETL-METADADOS-MICRODADOS-CENSO-EDUCACAO).
