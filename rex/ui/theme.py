"""Paleta visual, rótulos e constantes compartilhadas da interface Flet do REX."""

from __future__ import annotations

from rex.workbook import WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE

COLORS: dict[str, str] = {
    "page": "#F5F1E7",
    "surface": "#FFFEFA",
    "surface_muted": "#EEE8D9",
    "surface_tinted": "#FAF7EF",
    "border": "#D9CFBA",
    "border_strong": "#897C63",
    "text": "#30251C",
    "muted": "#645849",
    "header": "#353D20",
    "header_border": "#868B5E",
    "on_header_muted": "#E7DFC0",
    "status_dot": "#FFD36B",
    "status_error": "#FFA590",
    "primary": "#A33E20",
    "primary_hover": "#763019",
    "primary_soft": "#FBECDD",
    "success": "#566625",
    "success_text": "#39451C",
    "success_soft": "#EFF3DE",
    "danger": "#AB242D",
    "danger_soft": "#FFEFEC",
    "warning_soft": "#FFF1CB",
    "warning_text": "#77470F",
    "locked": "#F2EFE6",
    "locked_note": "#EAE5D7",
    "disabled": "#E5DFD1",
    "disabled_text": "#625A4C",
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
