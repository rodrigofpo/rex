"""Motor físico-químico híbrido (Estequiometria Ponderada + NNLS + Clustering) do REX."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

from rex.analysis.catalog import CompoundCatalog, CompoundEntry
from rex.analysis.contracts import (
    AnalysisConfig,
    CompoundCandidate,
    PhaseRole,
    PointCompoundAnalysis,
    SampleCompoundAnalysis,
    SampleCompoundCandidate,
)
from rex.analysis.hierarchy import EDSPoint, EDSSample, ElementMeasurement

_LIGHT_UNCERTAINTY_FACTOR: dict[str, float] = {
    "C": 2.2,
    "N": 2.2,
    "O": 1.65,
    "F": 1.5,
}
_TYPICAL_METAL_COATINGS = frozenset({"Au", "Pd", "Pt"})


@dataclass(frozen=True)
class _PreparedPoint:
    point: EDSPoint
    fractions: dict[str, float]
    weights: dict[str, float]
    discounted_pct: float
    trace_elements: frozenset[str]


@dataclass(frozen=True)
class _PureMatch:
    entry: CompoundEntry
    effective_fractions: dict[str, float]
    residual: float
    missing_fraction: float
    unexplained_fraction: float
    score: float
    matched_elements: frozenset[str]
    unexplained_elements: frozenset[str]


@dataclass(frozen=True)
class _MixtureMatch:
    entries: tuple[CompoundEntry, ...]
    shares: tuple[float, ...]
    residual: float
    score: float


class HybridCompoundDecisionModel:
    """Identifica compostos prováveis em 2 níveis: ponto EDS e conjunto de pontos."""

    name = "REX Hybrid Stoichiometric-NNLS Engine"
    version = "1.0.0"
    is_placeholder = False

    def __init__(
        self,
        config: AnalysisConfig | None = None,
        catalog: CompoundCatalog | None = None,
    ) -> None:
        self.config = config or AnalysisConfig()
        base_catalog = catalog if catalog is not None else CompoundCatalog.default()
        if self.config.custom_catalog_path is not None:
            extra = CompoundCatalog.from_json_file(self.config.custom_catalog_path)
            base_catalog = base_catalog.merged_with(extra)
        self.catalog = base_catalog

    def _prepare_point(self, point: EDSPoint) -> _PreparedPoint:
        ignored = self.config.ignored_elements
        kept: list[ElementMeasurement] = []
        discounted_pct = 0.0
        trace_elements: set[str] = set()

        non_ignored = [m for m in point.measurements if m.element not in ignored]
        for m in point.measurements:
            if m.element in ignored:
                discounted_pct += max(0.0, m.atomic_pct)

        for m in non_ignored:
            if len(non_ignored) > 1 and m.atomic_pct < self.config.min_element_atomic_pct:
                trace_elements.add(m.element)
            else:
                kept.append(m)

        if not kept and non_ignored:
            kept = non_ignored

        total_atomic = sum(max(0.0, m.atomic_pct) for m in kept)
        if total_atomic <= 0.0:
            return _PreparedPoint(
                point=point,
                fractions={},
                weights={},
                discounted_pct=discounted_pct,
                trace_elements=frozenset(trace_elements),
            )

        fractions: dict[str, float] = {}
        weights: dict[str, float] = {}
        for m in kept:
            frac = max(0.0, m.atomic_pct) / total_atomic
            fractions[m.element] = frac
            if m.sigma_weight is not None and m.weight_pct > 0.0:
                rel_unc = min(0.5, max(0.01, m.sigma_weight / max(m.weight_pct, 0.1)))
            else:
                rel_unc = 0.05
            light_factor = _LIGHT_UNCERTAINTY_FACTOR.get(m.element, 1.0)
            tau = max(0.015, frac * rel_unc * light_factor + 0.012 * light_factor)
            weights[m.element] = 1.0 / tau

        return _PreparedPoint(
            point=point,
            fractions=fractions,
            weights=weights,
            discounted_pct=discounted_pct,
            trace_elements=frozenset(trace_elements),
        )

    def _effective_entry_fractions(self, entry: CompoundEntry) -> dict[str, float]:
        """Retorna a estequiometria efetiva do composto considerando recobrimento descontado."""
        ignored = self.config.ignored_elements
        overlap = entry.elements & ignored
        if not overlap:
            return entry.atomic_fractions()
        # Se C foi descontado como recobrimento condutor, projeta carbonatos na razão cátion/O,
        # mas não projeta carbetos (evita confundir SiC com Si metálico).
        if overlap == {"C"} and entry.category == "carbonato":
            return entry.atomic_fractions(excluded_elements=frozenset({"C"}))
        return {}

    def _score_pure_entry(
        self,
        prepared: _PreparedPoint,
        entry: CompoundEntry,
    ) -> _PureMatch | None:
        obs_fracs = prepared.fractions
        if not obs_fracs:
            return None
        entry_fracs = self._effective_entry_fractions(entry)
        if not entry_fracs:
            return None

        obs_elements = frozenset(obs_fracs.keys())
        entry_elements = frozenset(entry_fracs.keys())
        matched = obs_elements & entry_elements
        if not matched:
            return None

        # Exige pelo menos um elemento estrutural (não apenas O isolado) em comum
        non_oxygen_entry = entry_elements - {"O"}
        if non_oxygen_entry and not (matched & non_oxygen_entry):
            return None

        universe = sorted(obs_elements | entry_elements)
        obs_vec = np.array([obs_fracs.get(el, 0.0) for el in universe], dtype=float)
        ref_vec = np.array([entry_fracs.get(el, 0.0) for el in universe], dtype=float)
        w_vec = np.array(
            [
                prepared.weights.get(
                    el,
                    1.0 / (0.025 * _LIGHT_UNCERTAINTY_FACTOR.get(el, 1.0)),
                )
                for el in universe
            ],
            dtype=float,
        )

        diff = obs_vec - ref_vec
        residual = float(math.sqrt(float(np.sum((w_vec * diff) ** 2) / np.sum(w_vec**2))))

        missing_elements = entry_elements - obs_elements
        missing_fraction = sum(entry_fracs[el] for el in missing_elements)
        unexplained_elements = obs_elements - entry_elements
        unexplained_fraction = sum(obs_fracs[el] for el in unexplained_elements)

        # Penaliza fortemente ausência de elementos majoritários exigidos pela fórmula
        sigma_0 = 0.078
        score = math.exp(-((residual**2) / (2.0 * (sigma_0**2))))
        score *= math.exp(-4.5 * missing_fraction)
        score *= math.exp(-1.4 * unexplained_fraction)

        return _PureMatch(
            entry=entry,
            effective_fractions=entry_fracs,
            residual=residual,
            missing_fraction=missing_fraction,
            unexplained_fraction=unexplained_fraction,
            score=float(max(0.0, min(1.0, score))),
            matched_elements=matched,
            unexplained_elements=unexplained_elements,
        )

    def _solve_sparse_nnls(
        self,
        prepared: _PreparedPoint,
        pure_matches: list[_PureMatch],
    ) -> _MixtureMatch | None:
        obs_fracs = prepared.fractions
        obs_elements = frozenset(obs_fracs.keys())
        if len(obs_elements) < 2:
            return None

        # Sub-fases cujos elementos efetivos estão contidos nos elementos observados no ponto
        subset_matches = [
            match
            for match in pure_matches
            if frozenset(match.effective_fractions.keys()).issubset(obs_elements)
        ]
        # Remove entradas com vetores efetivos quase idênticos mantendo a de maior score
        subset_matches.sort(key=lambda item: (-item.score, item.residual))
        deduped: list[_PureMatch] = []
        elements_order = sorted(obs_elements)
        deduped_vecs: list[np.ndarray] = []
        for match in subset_matches:
            vec = np.array([match.effective_fractions.get(el, 0.0) for el in elements_order])
            if any(float(np.linalg.norm(vec - prev)) < 0.04 for prev in deduped_vecs):
                continue
            deduped.append(match)
            deduped_vecs.append(vec)
            if len(deduped) >= 10:
                break

        if len(deduped) < 2:
            return None

        obs_vec = np.array([obs_fracs[el] for el in elements_order], dtype=float)
        w_vec = np.array([prepared.weights[el] for el in elements_order], dtype=float)
        weighted_obs = w_vec * obs_vec
        w_norm_sq = float(np.sum(w_vec**2))

        best_mix: _MixtureMatch | None = None
        best_objective = float("inf")
        parsimony_step = 0.024

        max_components = min(3, len(deduped), len(elements_order))
        for r in range(2, max_components + 1):
            for indices in itertools.combinations(range(len(deduped)), r):
                basis = np.column_stack([deduped_vecs[idx] for idx in indices])
                # Garante que a combinação cobre mais elementos do que qualquer fase isolada
                combined_elements: set[str] = set()
                for idx in indices:
                    combined_elements.update(deduped[idx].effective_fractions.keys())
                if len(combined_elements) <= max(
                    len(deduped[idx].effective_fractions) for idx in indices
                ):
                    # Ainda permite misturas no mesmo espaço elementar (ex.: Al2O3 + SiO2 vs Mulita)
                    pass

                weighted_basis = w_vec[:, None] * basis
                if np.linalg.matrix_rank(weighted_basis) < r:
                    continue
                coeffs, _, _, _ = np.linalg.lstsq(weighted_basis, weighted_obs, rcond=None)
                if np.any(coeffs < 0.08):
                    continue
                total_coeff = float(np.sum(coeffs))
                if total_coeff <= 0.0:
                    continue
                shares = coeffs / total_coeff
                if np.any(shares < 0.08):
                    continue

                predicted = basis @ shares
                residual = float(
                    math.sqrt(float(np.sum((w_vec * (predicted - obs_vec)) ** 2) / w_norm_sq))
                )
                objective = residual + parsimony_step * (r - 1)
                if objective < best_objective:
                    best_objective = objective
                    mix_score = float(math.exp(-((residual**2) / (2.0 * (0.078**2)))))
                    best_mix = _MixtureMatch(
                        entries=tuple(deduped[idx].entry for idx in indices),
                        shares=tuple(float(s) for s in shares),
                        residual=residual,
                        score=max(0.0, min(1.0, mix_score)),
                    )

        return best_mix

    def _analyze_prepared_point(self, prepared: _PreparedPoint) -> PointCompoundAnalysis:
        if not prepared.fractions:
            return PointCompoundAnalysis(point=prepared.point, candidates=(), is_likely_mixture=False)

        pure_matches: list[_PureMatch] = []
        for entry in self.catalog.entries:
            match = self._score_pure_entry(prepared, entry)
            if match is not None:
                pure_matches.append(match)

        pure_matches.sort(key=lambda item: (-item.score, item.residual, item.entry.formula))

        best_pure_residual = pure_matches[0].residual if pure_matches else 1.0
        best_mix: _MixtureMatch | None = None
        if self.config.enable_mixture_nnls:
            best_mix = self._solve_sparse_nnls(prepared, pure_matches)

        is_mixture = False
        if best_mix is not None:
            r = len(best_mix.entries)
            parsimony_penalty = 0.024 * (r - 1)
            if (best_mix.residual + parsimony_penalty) < (best_pure_residual - 0.020) and best_mix.residual < 0.095:
                is_mixture = True

        candidates: list[CompoundCandidate] = []
        seen_formulas: set[str] = set()
        obs_elements = frozenset(prepared.fractions.keys())

        if is_mixture and best_mix is not None:
            mix_desc = " + ".join(
                f"~{share * 100:.0f}% {entry.formula}"
                for entry, share in sorted(
                    zip(best_mix.entries, best_mix.shares),
                    key=lambda pair: -pair[1],
                )
            )
            for entry, share in sorted(
                zip(best_mix.entries, best_mix.shares),
                key=lambda pair: -pair[1],
            ):
                eff_els = frozenset(self._effective_entry_fractions(entry).keys())
                # Confiança do componente na mistura ponderada pela qualidade global do ajuste
                comp_score = float(min(0.98, best_mix.score * (0.72 + 0.28 * share)))
                rationale = (
                    f"Mistura multifásica NNLS ({mix_desc}; resíduo {best_mix.residual:.3f})."
                )
                if entry.eds_note:
                    rationale = f"{rationale} {entry.eds_note}"
                candidates.append(
                    CompoundCandidate(
                        formula=entry.formula,
                        name=entry.name,
                        score=round(comp_score, 4),
                        stoichiometric_residual=round(best_mix.residual, 4),
                        matched_elements=obs_elements & eff_els,
                        unexplained_elements=obs_elements - eff_els,
                        rationale=rationale,
                        estimated_fraction=round(share, 4),
                    )
                )
                seen_formulas.add(entry.formula)

        for match in pure_matches:
            if len(candidates) >= 5:
                break
            if match.entry.formula in seen_formulas:
                continue
            if match.score < 0.25 and candidates:
                break
            rationale = f"Ajuste estequiométrico direto (resíduo {match.residual:.3f})."
            if match.entry.eds_note:
                rationale = f"{rationale} {match.entry.eds_note}"
            candidates.append(
                CompoundCandidate(
                    formula=match.entry.formula,
                    name=match.entry.name,
                    score=round(match.score, 4),
                    stoichiometric_residual=round(match.residual, 4),
                    matched_elements=match.matched_elements,
                    unexplained_elements=match.unexplained_elements,
                    rationale=rationale,
                    estimated_fraction=1.0 if not is_mixture and not candidates else None,
                )
            )
            seen_formulas.add(match.entry.formula)

        return PointCompoundAnalysis(
            point=prepared.point,
            candidates=tuple(candidates),
            is_likely_mixture=is_mixture,
        )

    @staticmethod
    def _cluster_prepared_points(
        prepared_points: list[_PreparedPoint],
        distance_threshold: float = 0.18,
    ) -> list[list[int]]:
        """Agrupa pontos composicionalmente semelhantes via complete-linkage em NumPy."""
        n = len(prepared_points)
        if n == 0:
            return []
        if n == 1:
            return [[0]]

        universe = sorted({el for pt in prepared_points for el in pt.fractions})
        if not universe:
            return [list(range(n))]

        matrix = np.array(
            [[pt.fractions.get(el, 0.0) for el in universe] for pt in prepared_points],
            dtype=float,
        )
        diff = matrix[:, None, :] - matrix[None, :, :]
        dist_matrix = np.sqrt(np.sum(diff**2, axis=-1))

        clusters: list[list[int]] = [[idx] for idx in range(n)]
        while len(clusters) > 1:
            best_pair: tuple[int, int] | None = None
            best_dist = float("inf")
            for i in range(len(clusters)):
                for j in range(i + 1, len(clusters)):
                    complete_dist = float(
                        np.max(dist_matrix[np.ix_(clusters[i], clusters[j])])
                    )
                    if complete_dist < best_dist:
                        best_dist = complete_dist
                        best_pair = (i, j)
            if best_pair is None or best_dist > distance_threshold:
                break
            i, j = best_pair
            clusters[i] = clusters[i] + clusters[j]
            del clusters[j]

        clusters.sort(key=lambda members: (-len(members), members[0]))
        return clusters

    def _analyze_cluster_centroid(
        self,
        sample: EDSSample,
        members: list[_PreparedPoint],
    ) -> PointCompoundAnalysis:
        universe = sorted({el for pt in members for el in pt.fractions})
        avg_fracs = {
            el: sum(pt.fractions.get(el, 0.0) for pt in members) / len(members)
            for el in universe
        }
        avg_weights = {
            el: float(
                np.mean([pt.weights[el] for pt in members if el in pt.weights])
            )
            if any(el in pt.weights for pt in members)
            else 25.0
            for el in universe
        }
        synthetic_point = EDSPoint(
            sample_name=sample.sample_name,
            micrograph=sample.micrograph,
            series_id=0,
            point_id=0,
            measurements=(),
        )
        centroid = _PreparedPoint(
            point=synthetic_point,
            fractions=avg_fracs,
            weights=avg_weights,
            discounted_pct=0.0,
            trace_elements=frozenset(),
        )
        return self._analyze_prepared_point(centroid)

    def analyze_sample(self, sample: EDSSample) -> SampleCompoundAnalysis:
        """Executa inferência em 2 níveis sobre todos os pontos de uma amostra."""
        if not sample.points:
            return SampleCompoundAnalysis(
                sample=sample,
                point_analyses=(),
                probable_compounds=(),
                warnings=("Amostra sem pontos EDS para inferência de compostos.",),
                cluster_count=0,
            )

        prepared_points = [self._prepare_point(point) for point in sample.points]
        point_analyses = [self._analyze_prepared_point(pt) for pt in prepared_points]
        clusters = self._cluster_prepared_points(prepared_points)

        # Mapeia cada ponto ao seu cluster e avalia o centroide de cada cluster
        point_to_cluster: dict[int, int] = {}
        centroid_boost: dict[str, float] = {}
        for c_idx, member_indices in enumerate(clusters):
            for p_idx in member_indices:
                point_to_cluster[p_idx] = c_idx
            centroid_analysis = self._analyze_cluster_centroid(
                sample, [prepared_points[idx] for idx in member_indices]
            )
            cluster_weight = len(member_indices) / len(sample.points)
            for cand in centroid_analysis.candidates[:3]:
                if cand.score >= 0.45:
                    frac = cand.estimated_fraction if cand.estimated_fraction is not None else 1.0
                    centroid_boost[cand.formula] = max(
                        centroid_boost.get(cand.formula, 0.0),
                        cand.score * (0.6 + 0.4 * cluster_weight * frac),
                    )

        # Agregação por composto ao longo de todos os pontos da amostra
        total_points = len(sample.points)
        evidence: dict[str, dict[str, object]] = {}

        for p_idx, analysis in enumerate(point_analyses):
            pt = analysis.point
            # Considera todos os componentes ativos de mistura ou o top 1-2 puros confiáveis
            active_candidates = (
                [c for c in analysis.candidates if c.estimated_fraction is not None]
                if analysis.is_likely_mixture
                else list(analysis.candidates[:1])
            )
            for cand in active_candidates:
                if cand.score < 0.35:
                    continue
                share = cand.estimated_fraction if cand.estimated_fraction is not None else 1.0
                bucket = evidence.setdefault(
                    cand.formula,
                    {
                        "name": cand.name,
                        "points": [],
                        "scores": [],
                        "shares": [],
                        "clusters": set(),
                    },
                )
                bucket["points"].append((pt.series_id, pt.point_id))  # type: ignore[union-attr]
                bucket["scores"].append(cand.score)  # type: ignore[union-attr]
                bucket["shares"].append(share)  # type: ignore[union-attr]
                bucket["clusters"].add(point_to_cluster[p_idx])  # type: ignore[union-attr]

        sample_candidates: list[SampleCompoundCandidate] = []
        for formula, bucket in evidence.items():
            supporting: tuple[tuple[int, int], ...] = tuple(bucket["points"])  # type: ignore[arg-type]
            scores: list[float] = bucket["scores"]  # type: ignore[assignment]
            shares: list[float] = bucket["shares"]  # type: ignore[assignment]
            coverage = len(supporting) / total_points
            mean_score = sum(scores) / len(scores)
            max_score = max(scores)
            global_share = sum(shares) / total_points
            c_boost = centroid_boost.get(formula, mean_score)

            # Probabilidade consolidada equilibra qualidade local (para não esconder inclusões)
            # e consistência global/centroide.
            probability = min(
                0.99,
                0.45 * mean_score + 0.30 * c_boost + 0.25 * max(coverage, max_score * 0.7),
            )

            role: PhaseRole
            if coverage >= 0.50 and global_share >= 0.32:
                role = "matriz_principal"
            elif coverage >= 0.30 or (len(supporting) >= 2 and global_share >= 0.15):
                role = "fase_secundaria"
            elif max_score >= 0.65 and coverage < 0.35:
                role = "inclusao_localizada"
            else:
                role = "traco"

            summary = (
                f"Presente em {len(supporting)}/{total_points} ponto(s) "
                f"(confiança local média {mean_score * 100:.0f}%, "
                f"participação média {global_share * 100:.0f}%)."
            )
            sample_candidates.append(
                SampleCompoundCandidate(
                    formula=formula,
                    name=str(bucket["name"]),
                    probability=round(probability, 4),
                    role=role,
                    supporting_points=supporting,
                    evidence_summary=summary,
                )
            )

        role_priority = {
            "matriz_principal": 0,
            "fase_secundaria": 1,
            "inclusao_localizada": 2,
            "traco": 3,
        }
        sample_candidates.sort(
            key=lambda item: (
                role_priority[item.role],
                -item.probability,
                -len(item.supporting_points),
                item.formula,
            )
        )

        # Avisos diagnósticos úteis ao pesquisador
        warnings: list[str] = []
        if self.config.ignored_elements:
            discounted_list = ", ".join(sorted(self.config.ignored_elements))
            warnings.append(
                f"Recobrimento descontado na inferência: {discounted_list} (dados brutos preservados)."
            )
        elif self.config.coating_preset == "none":
            for coat_el in sorted(_TYPICAL_METAL_COATINGS):
                present_low = [
                    pt
                    for pt in sample.points
                    if coat_el in pt.element_set and pt.atomic_fraction(coat_el) <= 0.18
                ]
                if len(present_low) >= max(1, math.ceil(total_points * 0.5)):
                    warnings.append(
                        f"Elemento '{coat_el}' detectado em {len(present_low)}/{total_points} pontos "
                        f"com baixa fração atômica — considere ativar o desconto de metalização."
                    )

        mixture_points = [a.point.short_code for a in point_analyses if a.is_likely_mixture]
        if mixture_points:
            warnings.append(
                f"{len(mixture_points)}/{total_points} ponto(s) indicam mistura multifásica "
                f"no volume de interação do feixe ({', '.join(mixture_points[:6])})."
            )

        weak_points = [
            a.point.short_code
            for a in point_analyses
            if not a.candidates or a.candidates[0].score < 0.35
        ]
        if weak_points:
            warnings.append(
                f"Ponto(s) sem correspondência forte no catálogo: {', '.join(weak_points[:6])}."
            )

        return SampleCompoundAnalysis(
            sample=sample,
            point_analyses=tuple(point_analyses),
            probable_compounds=tuple(sample_candidates[:8]),
            warnings=tuple(warnings),
            cluster_count=len(clusters),
        )
