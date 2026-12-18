"""Paleta visual, rótulos e constantes compartilhadas da interface Flet do REX."""

from __future__ import annotations

from rex.workbook import WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE

COLORS: dict[str, str] = {
    "page": "#F4F7F8",
    "surface": "#FFFFFF",
    "surface_muted": "#EAF0F2",
    "surface_tinted": "#F8FAFB",
    "border": "#C7D2D6",
    "border_strong": "#8CA0A6",
    "text": "#172326",
    "muted": "#526469",
    "primary": "#075E63",
    "primary_hover": "#06484C",
    "primary_soft": "#E9F3F5",
    "on_header_muted": "#C7E1E3",
    "success": "#247A4B",
    "success_text": "#164E32",
    "success_soft": "#EAF6EF",
    "danger": "#B42318",
    "danger_soft": "#FEF3F2",
    "warning_soft": "#FFF8EB",
    "warning_text": "#9A5B13",
    "locked": "#F0F3F4",
    "locked_note": "#E4EAEC",
    "disabled": "#DCE4E6",
    "disabled_text": "#596B70",
}

WORKBOOK_MODE_LABELS: dict[str, tuple[str, str]] = {
    WORKBOOK_MODE_CONSOLIDATED: (
        "Uma aba consolidada",
        "Todas as medições em uma única tabela (DadosCompletos + AmostrasDetectadas).",
    ),
    WORKBOOK_MODE_PER_SAMPLE: (
        "Uma aba por amostra",
        "Cria uma aba separada para cada amostra além do resumo geral.",
    ),
}

PHASE_ROLE_LABELS: dict[str, str] = {
    "matriz_principal": "Matriz principal",
    "fase_secundaria": "Fase secundária",
    "inclusao_localizada": "Inclusão localizada",
    "traco": "Fase traço",
}

COATING_OPTIONS: tuple[tuple[str, str], ...] = (
    ("none", "Nenhum recobrimento"),
    ("C", "Carbono (C)"),
    ("Au", "Ouro (Au)"),
    ("Au-Pd", "Ouro-Paládio (Au, Pd)"),
    ("Pt", "Platina (Pt)"),
)

PREVIEW_COLUMNS: tuple[tuple[str, str], ...] = (
    ("Amostra", "Amostra"),
    ("Micrografia", "Micrografia"),
    ("Serie", "Série"),
    ("Ponto", "Ponto"),
    ("Elemento", "Elemento"),
    ("TipoLinha", "Tipo de linha"),
    ("PercentualPeso", "% peso"),
    ("SigmaPeso", "Sigma"),
    ("PercentualAtomico", "% atômica"),
)

STEP_CAPTIONS: tuple[str, ...] = (
    "Escolher laudo",
    "Organizar XLSX",
    "Extrair dados",
    "Resultados",
)

HEADER_STATUS_CAPTIONS: tuple[str, ...] = (
    "Aguardando laudo",
    "Pronto para extrair",
    "Analisando o laudo",
    "Resultados prontos",
)
