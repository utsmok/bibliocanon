"""Cross-scheme topic merge: counts, measures, and the grouping ladder."""

import pytest

from bibliocanon import (
    association_measures,
    coassignment_counts,
    group_topics,
    normalize_label,
    spearman,
    term_key,
)


def test_normalize_label() -> None:
    assert normalize_label("  Blood  Pumps! ") == "blood pumps"
    assert normalize_label("Behçet's disease") == "behcet s disease"
    assert normalize_label("ECMO") == "ecmo"


def test_term_key_normalizes_the_name() -> None:
    assert term_key("mesh", "Oxygenators") == ("mesh", "oxygenators")


def test_coassignment_counts_and_measures() -> None:
    works = [
        [
            {"scheme": "mesh", "name": "Oxygenators"},
            {"scheme": "openalex-topic", "name": "oxygenators"},
            {"scheme": "keyword", "name": "ECMO"},
        ],
        [
            {"scheme": "mesh", "name": "Oxygenators"},
            {"scheme": "keyword", "name": "ECMO"},
        ],
        [
            {"scheme": "mesh", "name": "Oxygenators"},
            {"scheme": "keyword", "name": "dialysis"},
        ],
    ]
    pairs = coassignment_counts(works)
    by_key = {(p.scheme_a, p.term_a, p.scheme_b, p.term_b): p for p in pairs}
    # "oxygenators" fuses mesh and openalex-topic on the normalized name:
    # different schemes, same label -> pair with support 1.
    fused = by_key[("mesh", "oxygenators", "openalex-topic", "oxygenators")]
    assert fused.n_both == 1
    # mesh oxygenators x keyword ECMO appears in two works.
    ecmo = by_key[("keyword", "ecmo", "mesh", "oxygenators")]
    assert ecmo.n_both == 2 and ecmo.n_a == 2 and ecmo.n_b == 3
    p_b_given_a, pmi, jaccard = association_measures(ecmo)
    # both ECMO works also carry the MeSH term: conditional probability 1
    assert p_b_given_a == pytest.approx(1.0)
    assert jaccard == pytest.approx(2 / 3)  # 2 of the 3 oxygenator works have ECMO
    # oxygenators sit on every sampled work: co-assignment equals the
    # marginal, so the pair is independent (PMI 0) and the crosswalk
    # keeps it only through the support floor
    assert pmi == pytest.approx(0.0)


def test_spearman_ranks() -> None:
    assert spearman([1, 2, 3, 4], [2, 4, 6, 8]) == pytest.approx(1.0)
    assert spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 2, 2, 4], [1, 2, 2, 4]) == pytest.approx(1.0)  # ties
    assert spearman([1, 2], [2, 1]) is None  # too few pairs


def test_group_topics_ladder() -> None:
    rows = [
        {"scheme": "mesh", "name": "Oxygenators", "score": 0.9},
        {"scheme": "openalex-topic", "name": "oxygenators", "score": 0.8},
        {"scheme": "keyword", "name": "ECMO", "score": 0.7},
        {"scheme": "keyword", "name": "dialysis", "score": 0.6},
    ]
    # ECMO links to the oxygenator pair through the crosswalk...
    crosswalk = {("keyword", "ecmo"): {("mesh", "oxygenators")}}
    vectors = [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]]
    groups = group_topics(
        rows, crosswalk=crosswalk, embeddings=vectors, similar_threshold=0.85
    )
    labels = [sorted(m["name"] for m in g["members"]) for g in groups]
    assert ["ECMO", "Oxygenators", "oxygenators"] in labels
    assert ["dialysis"] in labels
    big = next(g for g in groups if len(g["members"]) == 3)
    assert big["members"][0]["group_method"] == "exact"  # identical labels
    assert big["members"][0]["score"] == 0.9  # highest score leads the group


def test_group_topics_marks_embedding_matches_similar() -> None:
    rows = [
        {"scheme": "mesh", "name": "Dialysis", "score": 0.9},
        {"scheme": "keyword", "name": "hemodialysis", "score": 0.4},
    ]
    vectors = [[1.0, 0.0], [0.995, 0.1]]
    groups = group_topics(rows, embeddings=vectors, similar_threshold=0.85)
    [group] = groups
    assert {m["name"] for m in group["members"]} == {"Dialysis", "hemodialysis"}
    methods = {m["name"]: m["group_method"] for m in group["members"]}
    assert set(methods.values()) == {"exact", "similar"}
    # below the threshold nothing merges
    groups = group_topics(rows, embeddings=[[1.0, 0.0], [-1.0, 0.0]])
    assert len(groups) == 2
