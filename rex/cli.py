"""
Interface de Linha de Comando (CLI) unificada para o REX.
"""

import sys
import argparse
from pathlib import Path
from rex import __version__
from rex.errors import REXError


def run_extract(args):
    docx_path = Path(args.docx)
    if not docx_path.is_file():
        print(f"Erro: O arquivo '{docx_path}' não foi encontrado.")
        sys.exit(1)

    output_dir = Path(args.output) if args.output else docx_path.parent
    custom_catalog = Path(args.catalog) if getattr(args, "catalog", None) else None
    coating_preset = getattr(args, "coating", "none")

    print("=" * 65)
    print(f"  REX v{__version__} — MEV-EDS REPORT EXTRACTOR")
    print("=" * 65)
    print(f"Arquivo de entrada: {docx_path.name} ({docx_path.stat().st_size / (1024 * 1024):.1f} MB)")
    print(f"Diretório de saída: {output_dir.resolve()}")
    if coating_preset != "none":
        print(f"Recobrimento descontado na inferência: {coating_preset}")
    print("-" * 65)

    from rex.services.workflow import ExtractionRequest, ExtractionService

    service = ExtractionService()
    try:
        outcome = service.execute(
            ExtractionRequest(
                source_name=docx_path.name,
                source_path=docx_path,
                output_dir=output_dir,
                workbook_mode=args.workbook_mode,
                coating_preset=coating_preset,
                custom_catalog_path=custom_catalog,
            ),
            status_callback=print,
        )
        df_dados = outcome.result.data

        print("\n[Exportação Concluída]")
        print(f"  -> Excel: {outcome.paths.excel.resolve()}")
        print(f"  -> CSV:   {outcome.paths.csv.resolve()}")

        print("\n" + "=" * 65)
        print("  RESUMO DA EXTRAÇÃO")
        print("=" * 65)
        print(f"Tempo total gasto:        {outcome.elapsed_seconds:.2f} segundos")
        print(f"Total de Amostras Lidas:   {outcome.samples_count}")
        print(f"Total de Linhas Químicas:  {outcome.rows_count}")

        if not df_dados.empty:
            print(f"Elementos Detectados:     {', '.join(outcome.elements_detected)}")
            print(f"Total de Pontos EDS:      {outcome.points_count}")
            print("\nPrévia dos primeiros registros:")
            print(
                df_dados[
                    ["Amostra", "Serie", "Ponto", "Elemento", "PercentualPeso", "PercentualAtomico"]
                ]
                .head(10)
                .to_string(index=False)
            )

        if outcome.analysis.samples:
            print("\n" + "=" * 65)
            print("  COMPOSTOS MAIS PROVÁVEIS POR AMOSTRA")
            print("=" * 65)
            for sample_analysis in outcome.analysis.samples:
                print(
                    f"\n• {sample_analysis.sample.sample_name} "
                    f"({sample_analysis.sample.point_count} ponto(s), "
                    f"{sample_analysis.cluster_count} cluster(es)):"
                )
                if sample_analysis.probable_compounds:
                    for cand in sample_analysis.probable_compounds[:4]:
                        pts = ", ".join(f"S{s}·P{p}" for s, p in cand.supporting_points)
                        print(
                            f"    - {cand.formula} ({cand.name}): "
                            f"{cand.probability * 100:.0f}% [{cand.role}] · pontos: {pts}"
                        )
                else:
                    print("    - Nenhum composto identificado com confiança suficiente.")
                for warning in sample_analysis.warnings:
                    print(f"    [Aviso] {warning}")

        print("\n[OK] Extração finalizada com sucesso!")

    except (REXError, ValueError, FileNotFoundError) as exc:
        print(f"\n[ERRO] {exc}")
        sys.exit(1)
    except Exception as exc:
        print(f"\n[ERRO CRÍTICO] Falha inesperada durante a extração: {exc}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def run_web(args):
    try:
        from rex.ui.app import launch_web_app
    except ImportError as exc:
        print(f"\n[ERRO] Dependências da interface Web (Flet) não estão instaladas: {exc}")
        print("  • Instale com: python -m pip install 'flet>=1.1.0' 'flet-web>=1.1.0'\n")
        sys.exit(1)
    launch_web_app(port=args.port, open_browser=not args.no_browser)


def run_desktop(_args):
    try:
        from rex.ui.app import launch_desktop_app
    except ImportError as exc:
        print(f"\n[ERRO] Dependências da interface Desktop (Flet) não estão instaladas: {exc}")
        print("  • Instale com: python -m pip install 'flet>=1.1.0' 'flet-desktop>=1.1.0'\n")
        sys.exit(1)
    launch_desktop_app()


def main():
    parser = argparse.ArgumentParser(
        prog="rex",
        description="REX — MEV-EDS Report Extractor: Extração e estruturação determinística de laudos de microscopia."
    )
    parser.add_argument("-v", "--version", action="version", version=f"rex {__version__}")

    subparsers = parser.add_subparsers(dest="command", help="Comando a ser executado")

    # Comando 'extract'
    parser_extract = subparsers.add_parser("extract", help="Extrair dados de um laudo .docx")
    parser_extract.add_argument("docx", help="Caminho para o arquivo de laudo .docx")
    parser_extract.add_argument("-o", "--output", help="Diretório de saída para o Excel e CSV (opcional)")
    parser_extract.add_argument(
        "--workbook-mode",
        choices=("consolidated", "per-sample"),
        default="consolidated",
        help="Estrutura do Excel: consolidada ou uma planilha por amostra",
    )
    parser_extract.add_argument(
        "--coating",
        choices=("none", "C", "Au", "Au-Pd", "Pt"),
        default="none",
        help="Recobrimento/metalização condutora a descontar apenas na inferência de compostos",
    )
    parser_extract.add_argument(
        "--catalog",
        help="Caminho opcional para catálogo JSON adicional de compostos de referência",
    )
    parser_extract.set_defaults(func=run_extract)

    # Comando 'web'
    parser_web = subparsers.add_parser(
        "web",
        help="Iniciar a interface Web local no navegador (Flet Web, opção CLI)",
    )
    parser_web.add_argument("-p", "--port", type=int, default=8085, help="Porta local do servidor (padrão: 8085)")
    parser_web.add_argument("--no-browser", action="store_true", help="Não abrir o navegador automaticamente")
    parser_web.set_defaults(func=run_web)

    # Comando 'gui'
    parser_gui = subparsers.add_parser("gui", help="Iniciar a interface gráfica Desktop (Flet)")
    parser_gui.set_defaults(func=run_desktop)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    args.func(args)


if __name__ == "__main__":
    main()
