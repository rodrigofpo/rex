"""Modelos compartilhados entre extração, validação e exportação."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class ExtractionResult:
    """Dados estruturados produzidos pelo parser, ainda sem persistência."""

    data: pd.DataFrame
    samples: pd.DataFrame


@dataclass(frozen=True)
class ExportPaths:
    """Arquivos persistidos por uma exportação concluída."""

    excel: Path
    csv: Path


def count_eds_points(data: pd.DataFrame) -> int:
    """Conta pontos por amostra, micrografia e série, sem fundir números repetidos."""
    keys = ("Amostra", "Micrografia", "Serie", "Ponto")
    if data.empty or any(key not in data.columns for key in keys):
        return 0
    return int(data.loc[:, keys].drop_duplicates().shape[0])
