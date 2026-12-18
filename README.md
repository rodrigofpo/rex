# 🔬 REX — MEV-EDS Report Extractor

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![OCR Engine](https://img.shields.io/badge/OCR-RapidOCR%20(ONNX)-green.svg)](https://github.com/RapidAI/RapidOCR)
[![UI Framework](https://img.shields.io/badge/UI-Flet%201.1+-075E63.svg)](https://flet.dev/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)]()
[![DOI](https://zenodo.org/badge/github/1382651018.svg)](https://doi.org/10.5281/zenodo.24764130)

> **REX** (*MEV-EDS Report Extractor*) é uma ferramenta determinística e de alta precisão para extração, estruturação hierárquica e correlação de dados quantitativos de espectroscopia EDS e micrografias contidas em laudos laboratoriais do Microsoft Word (`.docx`).

---

## 🚀 Principais Recursos

* **⚡ 100% em Memória**: Processa arquivos de laudo diretamente em memória (`Path` ou stream `bytes` via `zipfile.ZipFile`), sem criar cópias `.zip` e sem I/O desnecessário em disco.
* **🎯 Precisão Determinística Linear**: Elimina descompassos de alinhamento associando tabelas de medição diretamente à micrografia que as antecede no fluxo OpenXML (`document.xml`).
* **🧠 RapidOCR Integrado (ONNX Runtime)**: Dispensa a instalação manual de binários externos como o Tesseract (`tesseract.exe`). Alta acurácia (>91%) em milissegundos rodando exclusivamente em CPU.
* **💻 Interface Unificada em Flet 1.1+**: Aplicação Desktop nativa multiplataforma (sem dependência de `tkinter`) com fluxo guiado em 4 etapas, tabela filtrável/paginada e **Explorador Mestre-Detalhe de Amostras & Pontos EDS** já preparado para o futuro modelo de decisão de compostos químicos.
* **🌐 Modo Web via CLI**: Para quem instala o REX via Python/CLI (como servidores Linux ou ambientes sem interface gráfica desktop), o comando `rex web` serve a mesma interface Flet no navegador local.
* **🧪 Domínio Hierárquico Preparado para Compostos (`rex/analysis/`)**: Estrutura automaticamente cada laudo em `Amostra → Série → Ponto → Elementos` com frações atômicas normalizadas, razões estequiométricas e protocolo plugável `CompoundDecisionModel`.
* **📊 Exportação Dupla e Segura**: Gera planilhas Excel (`.xlsx`) com abas estruturadas e arquivos `CSV` em `utf-8-sig`, validando integridade e preservando arquivos anteriores em caso de falha.
* **🛡️ Validação Preventiva**: Aplica limites de tamanho, conteúdo descompactado, XML, imagens e taxa de compactação antes do processamento.

---

## 📦 Distribuição sem instalar Python (Executáveis Desktop)

Na página de [Releases](https://github.com/rodrigofpo/rex/releases), cada sistema operacional possui **somente o seu executável GUI nativo pronto para duplo-clique** (sem precisar instalar Python nem abrir terminal):

| Plataforma | Arquivo da Release | Como usar |
| :--- | :--- | :--- |
| **Windows x64** | `rex-windows-x64.exe` | Baixe e dê duplo-clique diretamente (executável portátil, sem exigir Administrador/UAC). |
| **macOS Apple Silicon (M1–M4)** | `rex-macos-arm64.dmg` | Abra a imagem `.dmg` e execute/copie `REX.app`. |
| **macOS Intel** | `rex-macos-x64.dmg` | Abra a imagem `.dmg` e execute/copie `REX.app`. |
| **Linux x64** | `rex-linux-x64` | Marque como executável (`chmod +x rex-linux-x64`) e execute diretamente. |

> **Nota para usuários CLI e Web**: A opção de linha de comando (`rex extract`) e a interface Web local (`rex web`) são distribuídas através do pacote Python (`.whl` / `.tar.gz` na Release ou instalação a partir do código-fonte). O arquivo `SHA256SUMS.txt` permite conferir a integridade de todos os downloads.

---

## 🛠️ Instalação via Python (CLI + Web + Desktop)

Para instalar a partir do código-fonte (ou do `.whl` publicado na Release):

```bash
git clone https://github.com/rodrigofpo/rex.git
cd rex

# Criar ambiente virtual
python3 -m venv .venv
source .venv/bin/activate  # No Windows: .venv\Scripts\activate

# Instalar o pacote e suas dependências
python -m pip install .

# Para desenvolvimento, instalar em modo editável com testes:
python -m pip install -e ".[test]"
```

Para instalar diretamente o wheel baixado da Release sem build local:

```bash
python -m pip install --only-binary=:all: ./rex_eds-1.0.0-py3-none-any.whl
```

---

## 📖 Como Usar (Versão CLI / Python)

### 1. Interface Desktop Nativa (Flet)

```bash
python -m rex gui
```

### 2. Linha de Comando (CLI pura — sem carregar interface gráfica)

```bash
# Execução simples:
python -m rex extract "laudo_amostras.docx"

# Especificando pasta de saída:
python -m rex extract "laudo_amostras.docx" -o ./resultados

# Gerar uma planilha individual para cada amostra no mesmo arquivo Excel:
python -m rex extract "laudo_amostras.docx" --workbook-mode per-sample
```

### 3. Interface Web Local (Opção exclusiva para usuários da CLI)

Ideal para servidores Linux, sessões SSH ou ambientes sem bibliotecas gráficas desktop:

```bash
python -m rex web
# Acessível em: http://localhost:8085
```

---

## 📐 Arquitetura do Pipeline

```mermaid
flowchart LR
    A["Laudo .docx (Path ou BytesIO)"] --> B["OpenXML Linear Parser"]
    B -->|"Micrografia"| C["RapidOCR Engine (ONNX)"]
    C -->|"Amostra Ativa"| D["Parser Químico EDS"]
    B -->|"Tabela EDS"| D
    D --> E["ExtractionResult (.xlsx + .csv)"]
    D --> F["Hierarquia EDSSample / EDSPoint"]
    F --> G["CompoundDecisionModel (Protocol)"]
```

### Estrutura do Pacote

```text
rex/
├── rex/                            # Pacote Python principal
│   ├── core/
│   │   └── engine.py               # Motor determinístico (RapidOCR + OpenXML em Path ou bytes)
│   ├── analysis/
│   │   ├── hierarchy.py            # Hierarquia Amostra -> Série -> Ponto -> Elementos
│   │   └── contracts.py            # Contratos plugáveis CompoundDecisionModel / AnalysisReport
│   ├── services/
│   │   └── workflow.py             # ExtractionService e integração com SO desacoplados da UI
│   ├── ui/
│   │   ├── app.py                  # Aplicação unificada Flet 1.1+ (Desktop e Web CLI)
│   │   ├── desktop_entry.py        # Entrypoint GUI puro para executáveis das Releases
│   │   ├── state.py                # Controlador de estado testável sem servidor gráfico
│   │   ├── theme.py                # Paleta institucional e constantes visuais
│   │   └── components/             # Stepper, métricas, explorador de amostras e tabela paginada
│   ├── cli.py                      # Ponto de entrada CLI (extract, gui, web) com lazy loading
│   ├── errors.py                   # Exceções de domínio do REX
│   ├── exporter.py                 # Persistência transacional de Excel e CSV
│   ├── models.py                   # Contratos compartilhados de extração e exportação
│   ├── security.py                 # Validação preventiva OOXML e sanitização de uploads
│   ├── workbook.py                 # Geração e sanitização de planilhas Excel
│   └── __main__.py                 # Suporte a `python -m rex`
├── docs/                           # Documentação arquitetural e notas técnicas
├── tests/                          # Testes automatizados (motor, hierarquia, serviços, Flet)
├── pyproject.toml                  # Configuração de build (PEP 621)
├── requirements.txt                # Dependências mínimas multiplataforma
└── README.md
```

---

## 📊 Estrutura dos Dados Exportados

Por padrão, o Excel mantém as planilhas consolidadas `DadosCompletos` e `AmostrasDetectadas`. Com `--workbook-mode per-sample`, a primeira planilha contém o resumo das amostras detectadas e cada amostra recebe uma planilha individual.

| Coluna | Descrição | Exemplo |
| :--- | :--- | :--- |
| `Amostra` | Rótulo/código identificado via OCR | `A01 externo 071815` |
| `Micrografia` | Imagem física de origem no laudo | `media/image1.png` |
| `Serie` | Subsérie de análise da amostra | `1` |
| `Ponto` | Ponto específico de análise pontual EDS | `1`, `2`, `3`... |
| `Elemento` | Símbolo químico validado | `Si`, `Al`, `Fe`, `O` |
| `TipoLinha` | Tipo da linha de emissão de raios X | `K series` |
| `PercentualPeso` | Concentração em % de peso | `59.57` |
| `SigmaPeso` | Desvio / incerteza padrão | `0.23` |
| `PercentualAtomico` | Concentração em % atômica | `73.86` |

---

## 📄 Licença

Copyright © 2026 Rodrigo Fernando Pinheiro Oliveira.

Distribuído sob a licença **Apache 2.0**. Veja o arquivo [LICENSE](LICENSE) para mais detalhes.

**Autor**: Rodrigo Fernando Pinheiro Oliveira<br>
**Repositório**: [https://github.com/rodrigofpo/rex](https://github.com/rodrigofpo/rex)
