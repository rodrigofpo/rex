"""Estrutura hierárquica determinística: Amostra -> Série -> Ponto -> Elementos."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from rex.models import ExtractionResult

_NON_CATION_ELEMENTS = frozenset({"O", "C"})


@dataclass(frozen=True)
class ElementMeasurement:
    """Medição quantitativa de um elemento químico em um ponto EDS."""

    element: str
    line_type: str
    weight_pct: float
    sigma_weight: float | None
    atomic_pct: float
    atomic_fraction: float


@dataclass(frozen=True)
class EDSPoint:
    """Unidade de análise pontual EDS vinculada a uma amostra, micrografia e série."""

    sample_name: str
    micrograph: str
    series_id: int
    point_id: int
    measurements: tuple[ElementMeasurement, ...]

    @property
    def label(self) -> str:
        return f"Série {self.series_id} · Ponto {self.point_id}"

    @property
    def short_code(self) -> str:
        return f"S{self.series_id}·P{self.point_id}"

    @property
    def element_map(self) -> dict[str, ElementMeasurement]:
        return {item.element: item for item in self.measurements}

    @property
    def element_set(self) -> frozenset[str]:
        return frozenset(item.element for item in self.measurements)

    @property
    def total_weight_pct(self) -> float:
        return sum(item.weight_pct for item in self.measurements)

    @property
    def total_atomic_pct(self) -> float:
        return sum(item.atomic_pct for item in self.measurements)

    def atomic_fraction(self, element: str) -> float:
        measurement = self.element_map.get(element)
        return measurement.atomic_fraction if measurement is not None else 0.0

    def atomic_ratio(self, numerator: str, denominator: str) -> float | None:
        denom_value = self.atomic_fraction(denominator)
        if denom_value <= 0.0:
            return None
        num_value = self.atomic_fraction(numerator)
        if num_value <= 0.0:
            return None
        return num_value / denom_value

    @property
    def oxygen_to_cations_ratio(self) -> float | None:
        oxygen = self.atomic_fraction("O")
        if oxygen <= 0.0:
            return None
        cations = sum(
            item.atomic_fraction
            for item in self.measurements
            if item.element not in _NON_CATION_ELEMENTS
        )
        if cations <= 0.0:
            return None
        return oxygen / cations


@dataclass(frozen=True)
class EDSSample:
    """Agregação de todos os pontos e séries EDS pertencentes a uma amostra."""

    sample_index: int
    sample_name: str
    micrograph: str
    points: tuple[EDSPoint, ...]

    @property
    def point_count(self) -> int:
        return len(self.points)

    @property
    def series_ids(self) -> tuple[int, ...]:
        return tuple(sorted({point.series_id for point in self.points}))

    @property
    def elements_detected(self) -> tuple[str, ...]:
        unique_elements: set[str] = set()
        for point in self.points:
            unique_elements.update(point.element_set)
        return tuple(sorted(unique_elements))

    def points_by_series(self) -> dict[int, tuple[EDSPoint, ...]]:
        grouped: dict[int, list[EDSPoint]] = {}
        for point in self.points:
            grouped.setdefault(point.series_id, []).append(point)
        return {series: tuple(pts) for series, pts in grouped.items()}

    def element_frequency(self) -> dict[str, float]:
        """Fração [0.0, 1.0] de pontos da amostra nos quais cada elemento foi detectado."""
        if not self.points:
            return {}
        total_points = len(self.points)
        counts: dict[str, int] = {el: 0 for el in self.elements_detected}
        for point in self.points:
            for element in point.element_set:
                counts[element] = counts.get(element, 0) + 1
        return {el: count / total_points for el, count in counts.items()}

    def mean_atomic_fractions(self) -> dict[str, float]:
        """Média da fração atômica normalizada de cada elemento entre os pontos da amostra."""
        if not self.points:
            return {}
        total_points = len(self.points)
        return {
            el: sum(point.atomic_fraction(el) for point in self.points) / total_points
            for el in self.elements_detected
        }


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or pd.isna(value):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_optional_float(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or pd.isna(value):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def build_sample_hierarchy(result: ExtractionResult) -> tuple[EDSSample, ...]:
    """Converte o ExtractionResult tabular em objetos hierárquicos imutáveis."""
    data = result.data
    samples_df = result.samples

    ordered_samples: list[tuple[int, str, str]] = []
    seen_names: set[str] = set()

    if not samples_df.empty and "SampleName" in samples_df.columns:
        for idx, row in samples_df.iterrows():
            raw_name = row.get("SampleName")
            if raw_name is None or pd.isna(raw_name):
                continue
            name = str(raw_name).strip()
            if not name or name in seen_names:
                continue
            sample_index = _safe_int(row.get("SampleIndex"), default=len(ordered_samples) + 1)
            raw_image = row.get("ImageFile")
            micrograph = "" if raw_image is None or pd.isna(raw_image) else str(raw_image)
            ordered_samples.append((sample_index, name, micrograph))
            seen_names.add(name)

    if not data.empty and "Amostra" in data.columns:
        for _, row in data.iterrows():
            raw_name = row.get("Amostra")
            if raw_name is None or pd.isna(raw_name):
                continue
            name = str(raw_name).strip()
            if not name or name in seen_names:
                continue
            raw_image = row.get("Micrografia")
            micrograph = "" if raw_image is None or pd.isna(raw_image) else str(raw_image)
            ordered_samples.append((len(ordered_samples) + 1, name, micrograph))
            seen_names.add(name)

    if not ordered_samples:
        return ()

    points_by_sample: dict[str, dict[tuple[int, int, str], list[dict[str, Any]]]] = {
        name: {} for _, name, _ in ordered_samples
    }

    if not data.empty and "Amostra" in data.columns:
        for _, row in data.iterrows():
            raw_name = row.get("Amostra")
            if raw_name is None or pd.isna(raw_name):
                continue
            sample_name = str(raw_name).strip()
            if sample_name not in points_by_sample:
                continue
            raw_element = row.get("Elemento")
            if raw_element is None or pd.isna(raw_element):
                continue
            element = str(raw_element).strip()
            if not element:
                continue

            series_id = _safe_int(row.get("Serie"), default=1)
            point_id = _safe_int(row.get("Ponto"), default=1)
            raw_micro = row.get("Micrografia")
            micrograph = "" if raw_micro is None or pd.isna(raw_micro) else str(raw_micro)
            key = (series_id, point_id, micrograph)

            raw_line = row.get("TipoLinha")
            line_type = "" if raw_line is None or pd.isna(raw_line) else str(raw_line)

            points_by_sample[sample_name].setdefault(key, []).append(
                {
                    "element": element,
                    "line_type": line_type,
                    "weight_pct": _safe_float(row.get("PercentualPeso"), 0.0),
                    "sigma_weight": _safe_optional_float(row.get("SigmaPeso")),
                    "atomic_pct": _safe_float(row.get("PercentualAtomico"), 0.0),
                }
            )

    built_samples: list[EDSSample] = []
    for sample_index, sample_name, default_micrograph in ordered_samples:
        sample_points: list[EDSPoint] = []
        for (series_id, point_id, point_micrograph), raw_items in points_by_sample[sample_name].items():
            atomic_sum = sum(max(0.0, item["atomic_pct"]) for item in raw_items)
            measurements = tuple(
                ElementMeasurement(
                    element=item["element"],
                    line_type=item["line_type"],
                    weight_pct=item["weight_pct"],
                    sigma_weight=item["sigma_weight"],
                    atomic_pct=item["atomic_pct"],
                    atomic_fraction=(
                        max(0.0, item["atomic_pct"]) / atomic_sum if atomic_sum > 0.0 else 0.0
                    ),
                )
                for item in raw_items
            )
            sample_points.append(
                EDSPoint(
                    sample_name=sample_name,
                    micrograph=point_micrograph or default_micrograph,
                    series_id=series_id,
                    point_id=point_id,
                    measurements=measurements,
                )
            )
        built_samples.append(
            EDSSample(
                sample_index=sample_index,
                sample_name=sample_name,
                micrograph=default_micrograph,
                points=tuple(sample_points),
            )
        )

    return tuple(built_samples)
