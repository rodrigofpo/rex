"""Entrypoint GUI dedicado para os executáveis Desktop nativos das releases."""

from __future__ import annotations

import os
import sys


def run_self_test() -> int:
    """Valida imports críticos do executável Desktop sem abrir janela gráfica (CI)."""
    import flet
    import flet_desktop

    import rex
    from rex.analysis import (
        CompoundCatalog,
        HybridCompoundDecisionModel,
        build_sample_hierarchy,
        contracts,
    )
    from rex.core.engine import EDSExtractorEngine
    from rex.services.workflow import ExtractionService
    from rex.ui.app import launch_desktop_app

    catalog = CompoundCatalog.default()
    assert flet.__version__
    assert flet_desktop is not None
    assert EDSExtractorEngine is not None
    assert build_sample_hierarchy is not None
    assert contracts.NullCompoundAnalyzer is not None
    assert len(catalog) >= 75
    assert HybridCompoundDecisionModel(catalog=catalog) is not None
    assert ExtractionService is not None
    assert launch_desktop_app is not None

    if sys.stdout is not None:
        print(
            f"REX Desktop OK ({rex.__version__} / Flet {flet.__version__} / "
            f"{len(catalog)} compostos)"
        )
    return 0


def main() -> None:
    if "--self-test" in sys.argv or os.environ.get("REX_SELF_TEST") == "1":
        sys.exit(run_self_test())

    from rex.ui.app import launch_desktop_app

    launch_desktop_app()


if __name__ == "__main__":
    main()
