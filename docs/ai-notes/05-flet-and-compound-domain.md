---
title: "Migração para Flet 1.1+ e Domínio Hierárquico para Compostos"
date: "2026-12-18"
type: "decision"
tags: ["flet", "architecture", "hierarchy", "compound-decision-model", "eds"]
summary: "Migração da UI duplicada (CustomTkinter + web.html) para Flet 1.1+ modular e criação das camadas rex/analysis e rex/services para o futuro modelo de decisão de compostos."
---

# 5. Migração para Flet 1.1+ e Preparação para o Modelo de Compostos

## Decisão 1: Substituição de CustomTkinter e HTML Manual por Flet 1.1+
* **Motivo**: Manter duas interfaces separadas (~3.600 linhas em `desktop.py` e `web.py`/`web.html`) e workarounds de Tcl/Tk/X11 no Linux duplicaria o custo de evolução para análises químicas interativas.
* **Solução**: Interface única modular em `rex/ui/` (`app.py`, `state.py`, `theme.py`, `components/`) usando APIs nativas do Flet `1.1+` (`ft.run`, `FilePicker` e `UrlLauncher` como `page.services`, `Dropdown.on_select`, `Button.content`, `asyncio.to_thread` para OCR não-bloqueante).
* **Segurança no Modo Web CLI**: Downloads gerados em `rex web` são copiados exclusivamente para um diretório temporário isolado (`assets_dir`), sem nunca expor o diretório de trabalho inteiro via HTTP.

## Decisão 2: Domínio Hierárquico (`rex/analysis/`) e Serviços (`rex/services/`)
* **Motivo**: O próximo passo do projeto é um modelo de decisão capaz de inferir os compostos mais prováveis de cada amostra analisando simultaneamente os elementos de cada ponto EDS e o conjunto de pontos da amostra.
* **Solução**:
  1. `rex/analysis/hierarchy.py`: converte `ExtractionResult` em `EDSSample → EDSPoint → ElementMeasurement` imutáveis com fração atômica normalizada, razões estequiométricas (`atomic_ratio`, `oxygen_to_cations_ratio`), frequência de elementos entre pontos (`element_frequency`) e frações médias (`mean_atomic_fractions`).
  2. `rex/analysis/contracts.py`: expõe `CompoundDecisionModel` (`Protocol`), `CompoundCandidate`, `PointCompoundAnalysis`, `SampleCompoundCandidate`, `SampleCompoundAnalysis`, `AnalysisReport` e `NullCompoundAnalyzer` (placeholder ativo até o modelo real ser plugado).
  3. `rex/services/workflow.py`: `ExtractionService` desacopla validação, extração (`Path` ou `bytes`), construção hierárquica, inferência e exportação da camada visual.
  4. `rex/ui/components/sample_explorer.py`: tela Mestre-Detalhe já pronta para exibir compostos prováveis por amostra e por ponto assim que um `CompoundDecisionModel` real for injetado.
