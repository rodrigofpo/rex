"""Catálogo multidomínio extensível de compostos químicos de referência para EDS."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

_EDS_INVISIBLE_ELEMENTS = frozenset({"H", "He"})


@dataclass(frozen=True)
class CompoundEntry:
    """Entrada canônica de um composto/fase com sua estequiometria observável em EDS."""

    id: str
    formula: str
    name: str
    category: str
    eds_stoichiometry: dict[str, float]
    eds_note: str = ""

    @property
    def elements(self) -> frozenset[str]:
        return frozenset(self.eds_stoichiometry.keys())

    def atomic_fractions(
        self,
        excluded_elements: frozenset[str] = frozenset(),
    ) -> dict[str, float]:
        """Retorna frações atômicas normalizadas (soma 1.0) após eventual exclusão."""
        filtered = {
            el: float(amount)
            for el, amount in self.eds_stoichiometry.items()
            if el not in excluded_elements and amount > 0.0
        }
        total = sum(filtered.values())
        if total <= 0.0:
            return {}
        return {el: amount / total for el, amount in filtered.items()}


class CompoundCatalog:
    """Coleção validada de compostos de referência, extensível via JSON externo."""

    def __init__(self, entries: tuple[CompoundEntry, ...]) -> None:
        self.entries = entries
        self._by_id = {entry.id: entry for entry in entries}

    def __len__(self) -> int:
        return len(self.entries)

    def get(self, entry_id: str) -> CompoundEntry | None:
        return self._by_id.get(entry_id)

    @classmethod
    def from_payload(cls, payload: Any) -> CompoundCatalog:
        """Constrói e valida um catálogo a partir de um dicionário JSON decodificado."""
        if not isinstance(payload, dict) or not isinstance(payload.get("compounds"), list):
            raise ValueError("O catálogo JSON deve ser um objeto contendo a lista 'compounds'.")

        parsed: list[CompoundEntry] = []
        seen_ids: set[str] = set()
        for idx, raw in enumerate(payload["compounds"]):
            if not isinstance(raw, dict):
                raise ValueError(f"Entrada de composto inválida no índice {idx}.")
            entry_id = str(raw.get("id", "")).strip()
            formula = str(raw.get("formula", "")).strip()
            name = str(raw.get("name", "")).strip()
            category = str(raw.get("category", "outro")).strip() or "outro"
            eds_note = str(raw.get("eds_note", "")).strip()
            raw_stoich = raw.get("eds_stoichiometry")

            if not entry_id or not formula or not name:
                raise ValueError(f"Composto no índice {idx} exige 'id', 'formula' e 'name'.")
            if entry_id in seen_ids:
                raise ValueError(f"ID de composto duplicado no catálogo: '{entry_id}'.")
            if not isinstance(raw_stoich, dict) or not raw_stoich:
                raise ValueError(f"Composto '{entry_id}' exige 'eds_stoichiometry' não vazio.")

            stoich: dict[str, float] = {}
            for element, value in raw_stoich.items():
                if not isinstance(element, str) or not element.isalpha() or len(element) > 3:
                    raise ValueError(f"Símbolo químico inválido '{element}' em '{entry_id}'.")
                if element in _EDS_INVISIBLE_ELEMENTS:
                    raise ValueError(
                        f"Elemento '{element}' não é detectável por EDS e não deve constar em '{entry_id}'."
                    )
                try:
                    numeric = float(value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Estequiometria inválida para '{element}' em '{entry_id}'."
                    ) from exc
                if numeric <= 0.0:
                    raise ValueError(
                        f"Estequiometria deve ser positiva para '{element}' em '{entry_id}'."
                    )
                stoich[element] = numeric

            seen_ids.add(entry_id)
            parsed.append(
                CompoundEntry(
                    id=entry_id,
                    formula=formula,
                    name=name,
                    category=category,
                    eds_stoichiometry=stoich,
                    eds_note=eds_note,
                )
            )

        if not parsed:
            raise ValueError("O catálogo JSON não contém nenhum composto válido.")
        return cls(tuple(parsed))

    @classmethod
    def from_json_file(cls, path: Path | str) -> CompoundCatalog:
        """Lê e valida um arquivo JSON de catálogo de compostos."""
        file_path = Path(path)
        if not file_path.is_file():
            raise FileNotFoundError(f"Arquivo de catálogo não encontrado: {file_path}")
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON inválido no catálogo '{file_path.name}': {exc}") from exc
        return cls.from_payload(payload)

    @classmethod
    def default(cls) -> CompoundCatalog:
        """Retorna o catálogo multidomínio padrão embutido no pacote."""
        return _load_default_catalog()

    def merged_with(self, extra: CompoundCatalog) -> CompoundCatalog:
        """Mescla entradas adicionais, sobrescrevendo por ID quando houver colisão."""
        merged: dict[str, CompoundEntry] = {entry.id: entry for entry in self.entries}
        for entry in extra.entries:
            merged[entry.id] = entry
        return CompoundCatalog(tuple(merged.values()))


@functools.lru_cache(maxsize=1)
def _load_default_catalog() -> CompoundCatalog:
    try:
        resource_text = (
            resources.files("rex.analysis")
            .joinpath("compounds_catalog.json")
            .read_text(encoding="utf-8")
        )
    except Exception:
        fallback_path = Path(__file__).with_name("compounds_catalog.json")
        resource_text = fallback_path.read_text(encoding="utf-8")
    return CompoundCatalog.from_payload(json.loads(resource_text))
