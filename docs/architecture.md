# Arquitetura e Engenharia do REX

O **REX (MEV-EDS Report Extractor)** foi projetado para resolver o problema de correlação e extração de dados quantitativos em laudos laboratoriais de Microscopia Eletrônica de Varredura (MEV) e Espectroscopia por Dispersão em Energia (EDS), oferecendo agora uma base modular em **Flet 1.1+** preparada para inferência de compostos químicos por ponto e por amostra.

---

## 1. Fluxo de Execução e Camadas

```mermaid
flowchart TD
    subgraph Interfaces["Canais de Distribuição"]
        BIN["Executável Desktop Nativo (.exe / .dmg / Linux bin)"]
        CLI["CLI Python (rex extract | rex web | rex gui)"]
    end

    subgraph Servicos["Camada de Aplicação (rex/services)"]
        SVC["ExtractionService"]
    end

    subgraph Nucleo["Extração Linear e Segurança (rex/core & security)"]
        LIMITS["Validação OOXML (Path ou BytesIO)"]
        PARSER["OpenXML Linear Parser + RapidOCR (ONNX)"]
        RESULT["ExtractionResult (DataFrames)"]
    end

    subgraph Dominio["Domínio Químico Hierárquico (rex/analysis)"]
        HIER["build_sample_hierarchy() -> EDSSample / EDSPoint"]
        MODEL["CompoundDecisionModel (Protocol plugável)"]
        REPORT["AnalysisReport (Compostos por Ponto e Amostra)"]
    end

    subgraph Persistencia["Exportação Transacional"]
        EXPORT["exporter.py + workbook.py (.xlsx e .csv)"]
    end

    BIN --> SVC
    CLI --> SVC
    SVC --> LIMITS
    LIMITS --> PARSER
    PARSER --> RESULT
    RESULT --> HIER
    HIER --> MODEL
    MODEL --> REPORT
    RESULT --> EXPORT
```

---

## 2. Decisões Arquiteturais Fundamentais

1. **Eliminação do Tesseract Externo**:
   - O uso do `rapidocr-onnxruntime` permite que o motor rode sem executáveis externos (`tesseract.exe`), alcançando >91% de confiança em milissegundos na CPU.
2. **Correlação Linear contra Quebra de Agrupamento**:
   - Em laudos onde uma amostra possui múltiplas áreas de varredura (repetindo `Point 1`), o REX só altera a amostra ao encontrar uma nova micrografia elegível na árvore OpenXML; retrocessos de ponto incrementam apenas `Serie`.
3. **Mapeamento de Transparência**:
   - Imagens PNG `RGBA`/`LA` são compostas sobre fundo branco em memória antes do OCR, evitando texto preto sobre fundo preto.
4. **Extração por `Path` ou Buffer em Memória (`extract_bytes`)**:
   - `EDSExtractorEngine.extract()` e `extract_bytes()` compartilham o mesmo parser OpenXML em memória sem gravar cópias temporárias de `.docx`.
5. **Motor Híbrido de Decisão de Compostos em 2 Níveis (`rex/analysis/`)**:
   - `build_sample_hierarchy()` transforma `ExtractionResult` em entidades imutáveis `EDSSample → EDSPoint → ElementMeasurement` com fração atômica normalizada, razões estequiométricas e frequência inter-pontos.
   - `HybridCompoundDecisionModel` (`rex/analysis/engine.py`) combina:
     1. **Nível do Ponto**: pré-processamento com desconto opcional de metalização (`C`, `Au`, `Au-Pd`, `Pt`) sem alterar os dados brutos exportados, matching estequiométrico ponderado por `SigmaPeso` e fatores ZAF de elementos leves (`C`, `N`, `O`, `F`), e **decomposição linear não-negativa esparsa (NNLS em NumPy para até 3 fases coexistentes)** com penalidade de parcimônia para detectar misturas no volume de interação do feixe.
     2. **Nível da Amostra**: clustering composicional *complete-linkage* entre os pontos da amostra e consolidação probabilística classificando cada composto em `matriz_principal`, `fase_secundaria`, `inclusao_localizada` ou `traco` com rastreabilidade dos pontos `(Serie, Ponto)`.
   - Catálogo multidomínio extensível em `rex/analysis/compounds_catalog.json` (~99 fases com estequiometria observável em EDS $Z \ge 5$), aceitando arquivos JSON extras via `--catalog`.
   - Os resultados são exibidos no Explorador Mestre-Detalhe da UI Flet, no resumo da CLI e nas abas `CompostosAmostras` e `CompostosPorPonto` do `.xlsx`.
6. **Interface Unificada em Flet 1.1+ e Separação de Canais**:
   - Uma única base visual modular (`rex/ui/`) elimina a duplicação anterior entre `CustomTkinter` e `http.server`/`web.html`, removendo qualquer dependência de `tkinter`.
   - **Releases por plataforma**: compilam `rex/ui/desktop_entry.py` em modo `--windowed` sem `flet_web`, entregando somente o executável GUI nativo (`.exe`, `.dmg`, binário Linux).
   - **Pacote Python / CLI**: mantém `rex extract` (sem importar `flet` ou `onnxruntime` na carga inicial), `rex gui` e `rex web` (opção Web dedicada aos usuários da CLI).

## 3. Limites Preventivos Padrão

O módulo `rex.security` valida metadados do contêiner ZIP e nomes de arquivo antes da descompactação (`DocumentLimits`, `validate_document_file`, `validate_document_bytes`, `validate_upload_filename` e `validate_archive`), cobrindo tamanho máximo (250 MB), quantidade de itens, volume descompactado, taxa de compactação, XMLs, imagens e contagem de pixels.
