---
title: "Interfaces Multiplataforma em Flet 1.1+ e Automação CI/CD"
date: "2026-12-18"
type: "rule"
tags: ["cli", "flet", "desktop", "web-ui", "github-actions", "cicd", "pyinstaller"]
summary: "Especificação da interface unificada em Flet 1.1+, separação entre executáveis nativos de Release e canal CLI/Web, e matriz de compilação no GitHub Actions."
---

# 4. Interfaces e Automação Multiplataforma

## Canais de Distribuição

1. **Executáveis Desktop Nativos (GitHub Releases)**:
   - Cada sistema operacional recebe somente o executável GUI correspondente compilado em modo `--windowed` a partir de `rex/ui/desktop_entry.py` (sem console e sem `flet_web`):
     - Windows x64: `rex-windows-x64.exe` (`--onefile --windowed`, portátil sem exigir Administrador/UAC).
     - macOS Intel & ARM64: `rex-macos-x64.dmg` e `rex-macos-arm64.dmg` (imagem nativa contendo `REX.app`).
     - Linux x64: `rex-linux-x64` (`--onefile --windowed`).
2. **Pacote Python / CLI (`.whl` / `pip install`)**:
   - **CLI (`rex extract <docx_path>`)**: processamento em lote no terminal sem carregar `flet` nem `onnxruntime` no import inicial.
   - **Web App Local (`rex web`)**: opção exclusiva da instalação CLI que serve a mesma interface Flet no navegador (`ft.AppView.WEB_BROWSER` via `flet-web`), ideal para servidores Linux headless.
   - **Desktop via CLI (`rex gui`)**: abre a janela nativa Flet Desktop a partir do ambiente Python.

## Automação CI/CD (GitHub Actions)

* **`.github/workflows/ci.yml`**: Roda testes cruzados em matriz (`ubuntu-latest`, `windows-latest`, `macos-latest` com Python 3.10, 3.11 e 3.12), sem necessidade de `python3-tk`, executando também `python -m rex.ui.desktop_entry --self-test`.
* **`.github/workflows/release.yml`**: Disparado em tags `v*`. Compila os executáveis Desktop nativos com PyInstaller (`--collect-all flet`, `--collect-all flet_desktop`, `--exclude-module flet_web`, `--collect-all rapidocr_onnxruntime`, `--collect-all onnxruntime`), executa smoke test via `REX_SELF_TEST=1` e publica os artefatos com `SHA256SUMS.txt`.
