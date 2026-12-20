"""Tests for configurable person-name matching (BC-85)."""

from __future__ import annotations

import unicodedata

import pytest

from bibliocanon.person_match import (
    CHINESE_SURNAMES,
    COMMON_EAST_SE_ASIAN_SURNAMES,
    KOREAN_SURNAMES,
    METHOD_FAMILY_UNIQUE,
    METHOD_FUZZY,
    METHOD_GIVEN_JOINED,
    METHOD_INITIALS,
    METHOD_MONONYM,
    METHOD_NAME_EXACT,
    METHOD_NAME_REVERSED,
    METHOD_ORCID,
    VIETNAMESE_SURNAMES,
    PersonCandidate,
    PersonMatchPolicy,
    aggregate_person_matches,
    bare_orcid,
    decompose_person_name,
    fold_text,
    indel_ratio,
    is_common_surname,
    match_person,
    norm_text,
    score_person_pair,
)


class TestNormalizationAndScripts:
    """Faults (b) and (c): Unicode-preserving folding and Vietnamese Đ/đ."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("王伟", "王伟"),
            ("김민재", "김민재"),
            ("山田太郎", "山田太郎"),
            ("Александр Иванов", "александриванов"),
            ("محمد علي", "محمدعلي"),
            ("Δημήτρης Παπαδόπουλος", "δημητρησπαπαδοπουλοσ"),
            ("Nguyễn Văn Đạt", "nguyenvandat"),
            ("Đỗ Minh Tuấn", "dominhtuan"),
            ("Đặng Thị Lan", "dangthilan"),
            ("Phạm Đức Huy", "phamduchuy"),
            ("Đinh", "dinh"),
            ("José María", "josemaria"),
            ("Søren Kierkegaard", "sorenkierkegaard"),
            ("Łukasz Kowalski", "lukaszkowalski"),
            ("Strauß", "strauss"),
            ("O’Brien", "obrien"),
            ("Ｗａｎｇ　Ｗｅｉ", "wangwei"),
            (None, ""),
            ("", ""),
        ],
    )
    def test_norm_text_preserves_scripts_and_latin_extensions(
        self, raw: str | None, expected: str
    ) -> None:
        assert norm_text(raw) == expected

    def test_hangul_nfd_and_nfc_compare_equal(self) -> None:
        nfc = unicodedata.normalize("NFC", "김민재")
        nfd = unicodedata.normalize("NFD", "김민재")
        assert norm_text(nfc) == norm_text(nfd) == "김민재"

    def test_japanese_kana_voicing_preserved(self) -> None:
        # Dakuten must not be stripped: か and が are distinct syllables.
        assert fold_text("が") != fold_text("か")
        assert norm_text("さとう がく") != norm_text("さとう かく")

    def test_arabic_tashkeel_stripped(self) -> None:
        assert norm_text("مُحَمَّد عَلِي") == norm_text("محمد علي")

    def test_non_latin_names_never_match_via_empty_key(self) -> None:
        target = PersonCandidate(id="1", name="王伟")
        other = PersonCandidate(id="2", name="李明")
        assert match_person(target, [other]) is None

    def test_non_latin_exact_and_reversed_cjk(self) -> None:
        target = PersonCandidate(id="p1", given="伟", family="王")
        cand_reversed = PersonCandidate(id="A1", name="王伟")
        cand_given_first = PersonCandidate(id="A2", name="伟王")

        m_rev = match_person(target, [cand_reversed])
        assert m_rev is not None
        assert m_rev.method == METHOD_NAME_REVERSED
        assert "script_preserved" in m_rev.reasons
        assert "reordered_order" in m_rev.reasons

        m_exact = match_person(target, [cand_given_first])
        assert m_exact is not None
        assert m_exact.method == METHOD_NAME_EXACT
        assert "script_preserved" in m_exact.reasons

    def test_non_latin_compound_surname_split(self) -> None:
        forms = decompose_person_name("欧阳明")
        assert forms.family == ("欧阳",)
        assert forms.given == ("明",)

        kr_forms = decompose_person_name("남궁민")
        assert kr_forms.family == ("남궁",)
        assert kr_forms.given == ("민",)

    def test_vietnamese_d_stroke_matches_ascii(self) -> None:
        target = PersonCandidate(id="p1", given="Văn Đạt", family="Nguyễn")
        m_exact = match_person(
            target, [PersonCandidate(id="A1", name="Van Dat Nguyen")]
        )
        assert m_exact is not None
        assert m_exact.method == METHOD_NAME_EXACT
        assert m_exact.decision == "auto"

        m_rev = match_person(target, [PersonCandidate(id="A2", name="Nguyen Van Dat")])
        assert m_rev is not None
        assert m_rev.method == METHOD_NAME_REVERSED
        assert m_rev.decision == "review"

    def test_vietnamese_d_stroke_reversed_order(self) -> None:
        target = PersonCandidate(id="p1", given="Đức Huy", family="Phạm")
        cand = PersonCandidate(id="A1", name="Pham Duc Huy")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_NAME_REVERSED
        assert m.decision == "review"


class TestReversedAndJoinedNames:
    """Faults (a) and (d): Family-Given order and hyphenated vs joined given."""

    def test_romanized_family_given_order_review_without_evidence(self) -> None:
        target = PersonCandidate(id="p1", given="Wei", family="Zhang")
        cand = PersonCandidate(id="A1", name="Zhang Wei")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_NAME_REVERSED
        assert m.decision == "review"
        assert "reordered_order" in m.reasons

    def test_romanized_family_given_auto_accepts_with_corroboration(self) -> None:
        target = PersonCandidate(
            id="p1",
            given="Wei",
            family="Zhang",
            affiliations=("University of Twente",),
        )
        cand = PersonCandidate(
            id="A1",
            name="Zhang Wei",
            affiliations=("University of Twente",),
        )
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_NAME_REVERSED
        assert m.corroborated is True
        assert m.decision == "auto"
        assert "corroborated_affiliation" in m.reasons

    def test_reversed_with_coauthor_corroboration(self) -> None:
        target = PersonCandidate(
            id="p1",
            given="Min-jae",
            family="Kim",
            coauthors=("J.B.F. van Erp",),
        )
        cand = PersonCandidate(
            id="A1",
            name="Kim Min-jae",
            coauthors=("J.B.F. van Erp",),
        )
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_NAME_REVERSED
        assert m.corroborated is True
        assert m.decision == "auto"
        assert "corroborated_coauthors" in m.reasons

    def test_reversed_initials_order(self) -> None:
        target = PersonCandidate(id="p1", given="Wei-Ming", family="Chen")
        cand = PersonCandidate(id="A1", name="Chen W. M.")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_INITIALS
        assert "reordered_order" in m.reasons

    def test_hyphenated_vs_joined_given_name(self) -> None:
        target = PersonCandidate(id="p1", given="Wei-Ming", family="Chen")
        cand_joined = PersonCandidate(id="A1", name="Weiming Chen")
        cand_spaced = PersonCandidate(id="A2", name="Wei Ming Chen")
        cand_inverted = PersonCandidate(id="A3", name="Chen, Weiming")
        cand_rev_joined = PersonCandidate(id="A4", name="Chen Weiming")

        m_joined = match_person(target, [cand_joined])
        assert m_joined is not None
        assert m_joined.method == METHOD_GIVEN_JOINED
        assert m_joined.decision == "auto"
        assert "joined_given" in m_joined.reasons

        m_spaced = match_person(target, [cand_spaced])
        assert m_spaced is not None
        assert m_spaced.method == METHOD_NAME_EXACT

        m_inv = match_person(target, [cand_inverted])
        assert m_inv is not None
        assert m_inv.method == METHOD_GIVEN_JOINED

        m_rev_joined = match_person(target, [cand_rev_joined])
        assert m_rev_joined is not None
        assert m_rev_joined.method == METHOD_GIVEN_JOINED
        assert "reordered_order" in m_rev_joined.reasons
        # Reordered + joined stays in review without corroboration.
        assert m_rev_joined.decision == "review"

    def test_korean_hyphenated_vs_joined(self) -> None:
        target = PersonCandidate(id="p1", given="Min-jae", family="Kim")
        cand = PersonCandidate(id="A1", name="Minjae Kim")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_GIVEN_JOINED

    def test_hyphenated_given_initials_do_not_match_single_initial(self) -> None:
        target = PersonCandidate(id="p1", given="Wei-Ming", family="Zhang")
        cand = PersonCandidate(id="A1", name="W. Zhang")
        # Common surname blocks family-unique and fuzzy; single initial misses "w m".
        assert match_person(target, [cand]) is None

    def test_hyphenated_given_matches_both_initials(self) -> None:
        target = PersonCandidate(id="p1", given="Wei-Ming", family="Zhang")
        for variant in ("W.-M. Zhang", "W.M. Zhang", "WM Zhang"):
            m = match_person(target, [PersonCandidate(id="A1", name=variant)])
            assert m is not None, f"expected {variant!r} to match"
            assert m.method == METHOD_INITIALS


class TestSurnameGuard:
    """Fault (e): expanded CJK + Korean + Vietnamese table without 'zhuy'."""

    def test_zhuy_typo_removed(self) -> None:
        assert "zhuy" not in CHINESE_SURNAMES
        assert "zhuy" not in COMMON_EAST_SE_ASIAN_SURNAMES

    def test_chinese_korean_vietnamese_coverage(self) -> None:
        assert {
            "zhang",
            "wang",
            "li",
            "chen",
            "zhao",
            "zhou",
            "zhu",
            "ouyang",
        } <= CHINESE_SURNAMES
        assert {
            "kim",
            "lee",
            "park",
            "choi",
            "jung",
            "kang",
            "yoon",
            "hwang",
        } <= KOREAN_SURNAMES
        assert {
            "nguyen",
            "tran",
            "le",
            "pham",
            "huynh",
            "hoang",
            "vo",
            "vu",
            "do",
            "dinh",
        } <= VIETNAMESE_SURNAMES

    def test_western_given_name_not_falsely_guarded(self) -> None:
        # "Lee" and "Han" are common Korean surnames, not Western surnames here.
        assert is_common_surname("Johnson", "Lee") is False
        assert is_common_surname("Jansen", "Han") is False
        # Dutch particle "van" in "van Erp" must not trigger Vietnamese "van".
        assert is_common_surname("van Erp", "J.B.F.") is False
        # Standalone Vietnamese "Van" is still guarded.
        assert is_common_surname("Van", "Anh") is True
        # When explicitly checking given as surname (reversed hypothesis), it triggers.
        assert is_common_surname("Johnson", "Lee", check_given=True) is True

    def test_conflicting_full_given_names_do_not_match_on_initials(self) -> None:
        target = PersonCandidate(id="p1", given="John", family="Smith")
        cand = PersonCandidate(id="A1", name="James Smith")
        policy = PersonMatchPolicy(
            rungs=(METHOD_ORCID, METHOD_NAME_EXACT, METHOD_INITIALS),
        )
        assert match_person(target, [cand], policy=policy) is None

    def test_common_surname_blocks_family_unique_and_fuzzy(self) -> None:
        for given, family, other_name in (
            ("Wei", "Wang", "Wu Wang"),
            ("Jisoo", "Kim", "Minho Kim"),
            ("An", "Nguyen", "Binh Nguyen"),
        ):
            target = PersonCandidate(id="p1", given=given, family=family)
            cand = PersonCandidate(id="A1", name=other_name)
            assert match_person(target, [cand]) is None

    def test_common_surname_still_matches_exact_and_orcid(self) -> None:
        target = PersonCandidate(
            id="p1", given="Jisoo", family="Kim", orcid="0000-0001-2345-6789"
        )
        cand = PersonCandidate(
            id="A1", name="J. Kim", orcid="https://orcid.org/0000-0001-2345-6789"
        )
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_ORCID
        assert m.decision == "auto"

    def test_western_given_lee_still_allows_family_unique(self) -> None:
        target = PersonCandidate(id="p1", given="Lee", family="Vandenberghe")
        cand = PersonCandidate(id="A1", name="L.K. Vandenberghe")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_FAMILY_UNIQUE


class TestFuzzyThresholds:
    """Fault (f): length-aware fuzzy floors for 2-5 char surnames."""

    def test_indel_ratio_matches_levenshtein_convention(self) -> None:
        assert round(indel_ratio("jbfvanerp", "jbvanerp"), 4) == 0.9412
        assert round(indel_ratio("jwang", "wwang"), 4) == 0.8
        assert indel_ratio("same", "same") == 1.0

    def test_length_aware_policy_thresholds(self) -> None:
        policy = PersonMatchPolicy.balanced()
        assert policy.fuzzy_threshold(2) == 0.85
        assert policy.fuzzy_threshold(3) == 0.88
        assert policy.fuzzy_threshold(4) == 0.90
        assert policy.fuzzy_threshold(5) == 0.91
        assert policy.fuzzy_threshold(6) == 0.92
        assert policy.fuzzy_threshold(10) == 0.92

    def test_short_uncommon_surname_dropped_middle_initial_passes_fuzzy(self) -> None:
        # "jbott" vs "jott" = 8/9 = 0.8889 >= 0.88 (3-char surname)
        policy = PersonMatchPolicy(
            rungs=(METHOD_ORCID, METHOD_NAME_EXACT, METHOD_INITIALS, METHOD_FUZZY),
        )
        target = PersonCandidate(id="p1", given="J.B.", family="Ott")
        cand = PersonCandidate(id="A1", name="J. Ott")
        m = match_person(target, [cand], policy=policy)
        assert m is not None
        assert m.method == METHOD_FUZZY
        assert m.decision == "review"
        assert m.fuzzy_ratio is not None
        assert m.fuzzy_ratio >= 0.88

        # 4-char surname: "jbdahl" vs "jdahl" = 10/11 = 0.9091 >= 0.90
        m4 = match_person(
            PersonCandidate(id="p2", given="J.B.", family="Dahl"),
            [PersonCandidate(id="A2", name="J. Dahl")],
            policy=policy,
        )
        assert m4 is not None
        assert m4.method == METHOD_FUZZY

    def test_single_initial_substitution_never_passes_fuzzy(self) -> None:
        policy = PersonMatchPolicy(
            rungs=(METHOD_ORCID, METHOD_NAME_EXACT, METHOD_INITIALS, METHOD_FUZZY),
        )
        for family in ("Li", "Ott", "Dahl", "Smidt", "Vandenberghe"):
            m = match_person(
                PersonCandidate(id="p1", given="J.", family=family),
                [PersonCandidate(id="A1", name=f"K. {family}")],
                policy=policy,
            )
            assert m is None, f"substitution should fail for {family}"

    def test_long_surname_missing_middle_initial_passes_fuzzy(self) -> None:
        policy = PersonMatchPolicy(
            rungs=(METHOD_ORCID, METHOD_NAME_EXACT, METHOD_INITIALS, METHOD_FUZZY),
        )
        target = PersonCandidate(id="p1", given="J.B.F.", family="van Erp")
        cand = PersonCandidate(id="A1", name="J.B. van Erp")
        m = match_person(target, [cand], policy=policy)
        assert m is not None
        assert m.method == METHOD_FUZZY
        assert m.fuzzy_ratio is not None
        assert round(m.fuzzy_ratio, 3) == 0.941


class TestMononymsAndPatronymics:
    """Fault (g): mononyms and Malay/Indonesian/Arabic/Tamil patronymics."""

    @pytest.mark.parametrize(
        ("display", "expected_given", "expected_family", "connector"),
        [
            ("Nurul Aina binti Ahmad", ("nurul", "aina"), ("ahmad",), "binti"),
            ("Nurul Aina bt. Ahmad", ("nurul", "aina"), ("ahmad",), "binti"),
            ("Nurul Aina bt Ahmad", ("nurul", "aina"), ("ahmad",), "binti"),
            ("Ahmad ibn Ibrahim", ("ahmad",), ("ibrahim",), "ibn"),
            ("Ravi a/l Subramaniam", ("ravi",), ("subramaniam",), "a/l"),
            ("Kavitha a/p Nair", ("kavitha",), ("nair",), "a/p"),
            ("Arjun s/o Kumar", ("arjun",), ("kumar",), "s/o"),
            ("Priya d/o Rajan", ("priya",), ("rajan",), "d/o"),
            ("Ahmad, Nurul Aina binti", ("nurul", "aina"), ("ahmad",), "binti"),
            ("binti Ahmad, Nurul Aina", ("nurul", "aina"), ("ahmad",), "binti"),
        ],
    )
    def test_patronymic_connector_extraction(
        self,
        display: str,
        expected_given: tuple[str, ...],
        expected_family: tuple[str, ...],
        connector: str,
    ) -> None:
        forms = decompose_person_name(display)
        assert forms.given == expected_given
        assert forms.family == expected_family
        assert forms.patronymic_connector == connector

    def test_patronymic_variants_match_and_flag_normalization(self) -> None:
        target = PersonCandidate(id="p1", name="Nurul Aina binti Ahmad")
        m_bt = score_person_pair(
            target, PersonCandidate(id="A1", name="Nurul Aina bt. Ahmad")
        )
        assert m_bt is not None
        assert m_bt.method == METHOD_NAME_EXACT

        m_drop = score_person_pair(
            target, PersonCandidate(id="A2", name="Nurul Aina Ahmad")
        )
        assert m_drop is not None
        assert m_drop.method == METHOD_NAME_EXACT
        assert "patronymic_normalized" in m_drop.reasons

        m_tamil = score_person_pair(
            PersonCandidate(id="p2", name="Ravi a/l Subramaniam"),
            PersonCandidate(id="A3", name="Ravi Subramaniam"),
        )
        assert m_tamil is not None
        assert "patronymic_normalized" in m_tamil.reasons

        m_so = score_person_pair(
            PersonCandidate(id="p3", name="Arjun s/o Kumar"),
            PersonCandidate(id="A4", name="Arjun Kumar"),
        )
        assert m_so is not None

        m_do = score_person_pair(
            PersonCandidate(id="p4", name="Priya d/o Rajan"),
            PersonCandidate(id="A5", name="Priya Rajan"),
        )
        assert m_do is not None

    def test_patronymic_gender_conflict_blocks_match(self) -> None:
        assert (
            score_person_pair(
                PersonCandidate(id="p1", name="Nurul Aina binti Ahmad"),
                PersonCandidate(id="A1", name="Nurul Aina bin Ahmad"),
            )
            is None
        )
        assert (
            score_person_pair(
                PersonCandidate(id="p2", name="Ravi a/l Subramaniam"),
                PersonCandidate(id="A2", name="Ravi a/p Subramaniam"),
            )
            is None
        )
        assert (
            score_person_pair(
                PersonCandidate(id="p3", name="Arjun s/o Kumar"),
                PersonCandidate(id="A3", name="Arjun d/o Kumar"),
            )
            is None
        )

    def test_mononym_matches_only_mononym_by_default(self) -> None:
        target = PersonCandidate(id="p1", name="Suharto")
        m_same = match_person(target, [PersonCandidate(id="A1", name="Suharto")])
        assert m_same is not None
        assert m_same.method == METHOD_MONONYM
        assert m_same.decision == "review"
        assert "mononym" in m_same.reasons

        # Must not merge mononym "Suharto" with full-named "Budi Suharto".
        assert (
            match_person(target, [PersonCandidate(id="A2", name="Budi Suharto")])
            is None
        )
        assert (
            match_person(
                PersonCandidate(id="p2", name="Budi Suharto"),
                [PersonCandidate(id="A1", name="Suharto")],
            )
            is None
        )

    def test_mononym_placeholder_and_duplicate_forms(self) -> None:
        f1 = decompose_person_name(given="-", family="Suharto")
        f2 = decompose_person_name(given="Suharto", family="Suharto")
        assert f1.is_mononym is True
        assert f2.is_mononym is True
        assert f1.family_only == f2.family_only == "suharto"


class TestWesternNamesAndPolicies:
    """Ensure Western particle/title handling and policy controls work cleanly."""

    def test_dutch_particles_and_titles(self) -> None:
        target = PersonCandidate(id="p1", given="dr. J.B.F.", family="van Erp")
        cand = PersonCandidate(id="A1", name="Jeroen Bernard François van Erp")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_INITIALS

        m_inv = match_person(
            PersonCandidate(id="p2", given="J.B.F.", family="van Erp"),
            [PersonCandidate(id="A2", name="Erp, dr. J.B.F. van")],
        )
        assert m_inv is not None
        assert m_inv.method == METHOD_INITIALS

    def test_compressed_initials_and_nicknames(self) -> None:
        target = PersonCandidate(id="p1", given="Jan AGM", family="van Dijk")
        cand = PersonCandidate(id="A1", name="J. A. G. M. van Dijk")
        m = match_person(target, [cand])
        assert m is not None
        assert m.method == METHOD_INITIALS

        m_nick = match_person(
            PersonCandidate(id="p2", given="Christiaan (Chrit)", family="Jansen"),
            [PersonCandidate(id="A2", name="Christiaan Jansen")],
        )
        assert m_nick is not None
        assert m_nick.method == METHOD_NAME_EXACT

    def test_ben_as_given_name_preserved(self) -> None:
        forms = decompose_person_name("Ben van Lier")
        assert forms.given == ("ben",)
        assert forms.family == ("van", "lier")

    def test_peer_family_blocks_family_unique(self) -> None:
        target = PersonCandidate(id="p1", given="A.", family="Vandenberghe")
        cand = PersonCandidate(id="A1", name="B. Vandenberghe")
        assert match_person(target, [cand], peer_families={"Vandenberghe"}) is None
        m = match_person(target, [cand], peer_families=set())
        assert m is not None
        assert m.method == METHOD_FAMILY_UNIQUE

    def test_ambiguous_exact_candidates_return_none(self) -> None:
        target = PersonCandidate(id="p1", given="Wei", family="Zhang")
        c1 = PersonCandidate(id="A1", name="Wei Zhang")
        c2 = PersonCandidate(id="A2", name="Wei Zhang")
        assert match_person(target, [c1, c2]) is None

    def test_strict_and_permissive_presets_and_json_round_trip(self) -> None:
        strict = PersonMatchPolicy.strict()
        reloaded = PersonMatchPolicy.from_json(strict.to_json())
        assert reloaded == strict

        # Strict disables mononym matching and queues reversed names for review.
        assert (
            match_person(
                PersonCandidate(id="p1", name="Suharto"),
                [PersonCandidate(id="A1", name="Suharto")],
                policy=strict,
            )
            is None
        )

        m_strict = match_person(
            PersonCandidate(id="p2", given="Wei", family="Zhang"),
            [PersonCandidate(id="A1", name="Zhang Wei", affiliations=("UT",))],
            policy=strict,
        )
        assert m_strict is not None
        assert m_strict.decision == "review"

        permissive = PersonMatchPolicy.permissive()
        m_perm = match_person(
            PersonCandidate(id="p3", name="Suharto"),
            [PersonCandidate(id="A2", name="Suharto")],
            policy=permissive,
        )
        assert m_perm is not None
        assert m_perm.decision == "auto"

    def test_aggregate_person_matches(self) -> None:
        m1 = match_person(
            PersonCandidate(id="p1", given="Wei", family="Zhang"),
            [PersonCandidate(id="A1", name="Wei Zhang")],
        )
        m2 = match_person(
            PersonCandidate(id="p1", given="Wei", family="Zhang"),
            [PersonCandidate(id="A2", name="Zhang Wei")],
        )
        assert m1 is not None and m2 is not None
        agg = aggregate_person_matches([m1, m2])
        assert agg is not None
        assert agg.candidate.id == "A1"
        assert agg.method == METHOD_NAME_EXACT
        assert agg.conflicts == 1
        assert agg.n_matches == 1

    def test_bare_orcid(self) -> None:
        assert (
            bare_orcid("https://orcid.org/0000-0003-0975-5189") == "0000-0003-0975-5189"
        )
        assert bare_orcid("orcid.org/0000-0001-2345-678X") == "0000-0001-2345-678x"
        assert bare_orcid(None) is None
