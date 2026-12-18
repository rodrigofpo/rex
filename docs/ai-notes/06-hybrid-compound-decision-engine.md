---
title: "Motor Híbrido de Decisão de Compostos (Estequiometria + NNLS + Clustering)"
date: "2026-12-18"
type: "decision"
tags: ["compound-decision-model", "nnls", "stoichiometry", "clustering", "coating", "eds"]
summary: "Arquitetura do motor físico-químico híbrido em 2 níveis (ponto e conjunto de pontos) em Python/NumPy puro com catálogo multidomínio extensível em JSON e exportação em abas dedicadas no Excel."
---

# 6. Motor Híbrido de Decisão de Compostos

## Decisão 1: Catálogo Multidomínio Extensível em JSON (`rex/analysis/compounds_catalog.json`)
* **Estrutura**: ~99 fases/compostos de referência cobrindo óxidos, hidróxidos, silicatos/argilominerais/vidros/cerâmicas, espineis/óxidos mistos, carbonatos, sulfatos/fosfatos, haletos, metais/ligas e sulfetos/carbetos/nitretos.
* **Regra EDS ($Z \ge 5$)**: Hidrogênio (`H`) e Hélio (`He`) não são detectáveis por EDS; cada entrada armazena a fórmula química canônica (`formula`) separada de `eds_stoichiometry` (apenas elementos detectáveis) e uma nota `eds_note` sobre polimorfos ou fases hidratadas.
* **Extensibilidade**: Usuários podem fornecer um JSON complementar via `--catalog` na CLI ou `AnalysisConfig(custom_catalog_path=...)`.

## Decisão 2: Inferência Híbrida em 2 Níveis sem Dependências Pesadas (`rex/analysis/engine.py`)
* **Implementação em NumPy puro**: Evita adicionar `scipy` ou `scikit-learn` ao empacotamento PyInstaller, mantendo os executáveis portáteis enxutos.
* **Nível 1 — Ponto EDS**:
  - Desconto opcional de metalização (`none`, `C`, `Au`, `Au-Pd`, `Pt`) aplicado somente à inferência (preservando 100% dos dados brutos em `DadosCompletos` e `.csv`). Quando `C` é descontado, carbonatos são projetados na razão cátion/oxigênio enquanto carbetos são suprimidos.
  - Pesos de precisão calibrados a partir de `SigmaPeso` e fatores de incerteza para elementos leves (`C`, `N`, `O`, `F`).
  - **NNLS Esparso Ponderado ($\le 3$ fases coexistentes)**: Resolve misturas no volume de interação do feixe via `numpy.linalg.lstsq` com penalidade de parcimônia, sinalizando `is_likely_mixture=True` e `estimated_fraction` por fase.
* **Nível 2 — Conjunto de Pontos da Amostra**:
  - Agrupamento *complete-linkage* em espaço de frações atômicas (`cluster_count`) + análise de centroides para separar `matriz_principal`, `fase_secundaria`, `inclusao_localizada` e `traco`, emitindo avisos diagnósticos (ex.: `Au`/`Pd`/`Pt` não descontado ou pontos com misturas).

## Decisão 3: Integração Completa (Excel, CLI e UI Flet)
* **Excel**: `write_excel_workbook` e `export_result` adicionam `CompostosAmostras` e `CompostosPorPonto` quando `analysis` não é placeholder, preservando retrocompatibilidade total quando omitido.
* **CLI (`rex extract`)**: Suporta `--coating` e `--catalog`, exibindo o ranking de compostos por amostra no terminal.
* **UI Flet**: Seletor de metalização na Etapa 2 e painel Mestre-Detalhe exibindo domínios composicionais, alertas âmbar, badge de mistura NNLS e cartões detalhados de candidatos por ponto.
