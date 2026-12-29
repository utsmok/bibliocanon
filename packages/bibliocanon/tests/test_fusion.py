from bibliocanon import (
    CardinalityWarning,
    ConflictLevel,
    EntityKind,
    Funding,
    FusionPolicy,
    Location,
    LocationKind,
    OaStatus,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    SourceMetrics,
    Topic,
    VenueRef,
    Work,
    WorkRef,
    WorkType,
    discrepancies,
    explain,
    fuse,
)

DOI = "doi:10.1002/adma.201806590"


def _person(
    name: str, orcid: str | None = None, *, family_first: bool = False, **extra
) -> PersonRef:
    given, family = name.rsplit(" ", 1)
    display = f"{family}, {given}" if family_first else name
    return PersonRef(name=display, given=given, family=family, orcid=orcid, **extra)


def test_registration_agency_wins_and_subtitle_join_is_not_a_conflict(make_record):
    (work,) = fuse(
        [
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                title="Handboek pijnrevalidatie: Voor de praktijk",
            ),
            make_record(
                "crossref",
                "c",
                same=[DOI],
                title="Handboek <i>pijnrevalidatie</i>",
                subtitle="Voor de praktijk",
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.title == "Handboek <i>pijnrevalidatie</i>"
    assert work.subtitle == "Voor de praktijk"
    assert work.provenance["title"].chosen == ["crossref"]
    assert work.provenance["title"].conflict is ConflictLevel.NONE


def test_venue_conflict_is_detected_on_issns_and_authority_keeps_crossref(make_record):
    # OpenCitations Meta named the venue of this Advanced Materials article "Movement Disorders".
    (work,) = fuse(
        [
            make_record(
                "opencitations",
                "br/1",
                same=[DOI],
                venue=VenueRef(name="Movement Disorders", issns=["0885-3185"]),
            ),
            make_record(
                "crossref",
                "c",
                same=[DOI],
                venue=VenueRef(
                    name="Advanced Materials", issns=["0935-9648", "1521-4095"]
                ),
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                venue=VenueRef(name="Advanced Materials", issns=["1521-4095"]),
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.venue is not None
    assert work.venue.name == "Advanced Materials"
    assert work.conflicts().keys() == {"venue"}
    assert (
        work.provenance["venue"].values["opencitations"]["name"] == "Movement Disorders"
    )


def test_online_and_print_year_differ_by_one_is_minor(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref", "c", same=[DOI], issued=PartialDate(year=2020, month=3)
            ),
            make_record(
                "openaire",
                "o",
                same=[DOI],
                issued=PartialDate(year=2019, month=12, day=23),
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.year == 2020
    assert work.provenance["issued"].conflict is ConflictLevel.MINOR
    assert work.conflicts() == {}
    assert work.conflicts(include_minor=True).keys() == {"issued"}


def test_orcids_union_by_family_name_not_position(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Ana Silva"), _person("Jan de Vries")],
            ),
            make_record(
                "openaire",
                "o",
                same=[DOI],
                authors=[
                    _person(
                        "Jan de Vries",
                        "0000-0002-1825-0097",
                        family_first=True,
                        orcid_pending=True,
                    ),
                    _person("Ana Silva", "0000-0001-5109-3700", family_first=True),
                ],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[
                    _person("Ana Silva"),
                    _person("Jan de Vries", "0000-0002-1825-0097"),
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.authors is not None
    assert [
        (p.name, p.orcid, p.orcid_sources, p.orcid_pending) for p in work.authors
    ] == [
        ("Ana Silva", "0000-0001-5109-3700", ["openaire"], False),
        ("Jan de Vries", "0000-0002-1825-0097", ["openalex", "openaire"], False),
    ]
    assert work.provenance["authors"].conflict is ConflictLevel.NONE


def test_different_orcids_for_one_author_is_a_conflict(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Ana Silva", "0000-0001-5109-3700")],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[_person("Ana Silva", "0000-0002-1825-0097")],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.authors is not None
    assert work.authors[0].orcid == "0000-0001-5109-3700"
    assert work.provenance["authors"].conflict is ConflictLevel.CONFLICT


def test_corresponding_flag_comes_from_the_source_that_states_it(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Ana Silva"), _person("Bo Chen")],
            ),
            make_record(
                "europepmc_fulltext",
                "PMC1",
                same=[DOI],
                authors=[
                    _person("Ana Silva", corresponding=False),
                    _person("Bo Chen", corresponding=True),
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    # Crossref says nothing about correspondence, so its author keeps ``None``
    # even though the full text marks the author as not corresponding.
    assert [author.corresponding for author in work.authors or []] == [None, True]


def test_confirmed_openaire_orcid_beats_openalex_and_pending_loses(make_record):
    # The lab trial checked ORCID records: when OpenAlex and OpenAIRE disagreed,
    # only a confirmed OpenAIRE claim listed the work (ijrefrig.2024.04.024).
    def fused(*, pending: bool) -> PersonRef:
        (work,) = fuse(
            [
                make_record(
                    "crossref", "c", same=[DOI], authors=[_person("Xudong Ma")]
                ),
                make_record(
                    "openalex",
                    "W1",
                    same=[DOI],
                    authors=[_person("Xudong Ma", "0000-0003-3565-8235")],
                ),
                make_record(
                    "openaire",
                    "o",
                    same=[DOI],
                    authors=[
                        _person(
                            "Xudong Ma", "0009-0008-4218-9450", orcid_pending=pending
                        )
                    ],
                ),
            ]
        )
        assert isinstance(work, Work)
        assert work.authors is not None
        assert work.provenance["authors"].conflict is ConflictLevel.CONFLICT
        return work.authors[0]

    confirmed = fused(pending=False)
    assert (confirmed.orcid, confirmed.orcid_sources) == (
        "0009-0008-4218-9450",
        ["openaire"],
    )
    assert fused(pending=True).orcid == "0000-0003-3565-8235"


def test_funding_merges_award_spellings_and_keeps_funders_apart(make_record):
    kwf = Pid(scheme="ror", value="01ve3sj70")
    stw = Pid(scheme="ror", value="04jsz6e67")
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                funding=[
                    Funding(
                        funder_name="KWF Kankerbestrijding", award="CRG /2022/006973"
                    )
                ],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                funding=[
                    Funding(
                        funder_name="KWF Kankerbestrijding",
                        funder_ids=[kwf],
                        award="CRG/2022/006973",
                    ),
                    Funding(
                        funder_name="Stichting voor de Technische Wetenschappen",
                        funder_ids=[stw],
                        award="CRG/2022/006973",
                    ),
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.funding is not None
    assert [(f.funder_name, f.funder_ids, f.sources) for f in work.funding] == [
        ("KWF Kankerbestrijding", [kwf], ["crossref", "openalex"]),
        ("Stichting voor de Technische Wetenschappen", [stw], ["openalex"]),
    ]


def test_metrics_stay_per_source_and_retraction_from_any_source(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                metrics=SourceMetrics(cited_by_count=229),
                retracted=False,
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                metrics=SourceMetrics(cited_by_count=362),
                retracted=True,
            ),
        ]
    )
    assert isinstance(work, Work)

    assert {source: m.cited_by_count for source, m in work.metrics.items()} == {
        "crossref": 229,
        "openalex": 362,
    }
    assert work.retracted is True
    assert work.provenance["retracted"].chosen == ["openalex"]


def test_policy_changes_the_winner_per_field(make_record):
    records = [
        make_record(
            "crossref",
            "c",
            same=[DOI],
            type=WorkType.ARTICLE,
            source_type="journal-article",
        ),
        make_record(
            "openalex", "W1", same=[DOI], type=WorkType.REVIEW, source_type="review"
        ),
    ]

    (default,) = fuse(records)
    assert isinstance(default, Work)
    (reviewed,) = fuse(
        records, FusionPolicy(fields={"work.type": ("openalex", "crossref")})
    )
    assert isinstance(reviewed, Work)

    assert (default.type, default.source_type) == (WorkType.ARTICLE, "journal-article")
    assert (reviewed.type, reviewed.source_type) == (WorkType.REVIEW, "review")
    assert reviewed.provenance["type"].conflict is ConflictLevel.MINOR


def test_locations_merge_by_url_and_later_sources_fill_gaps(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                locations=[Location(url="https://doi.org/10.1002/adma.201806590")],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                locations=[
                    Location(
                        url="http://doi.org/10.1002/adma.201806590/",
                        kind=LocationKind.PUBLISHER,
                        host="Advanced Materials",
                        version="published",
                        primary=True,
                    ),
                    Location(
                        url="https://ris.utwente.nl/ws/files/1/adma.pdf",
                        pdf=True,
                        kind=LocationKind.REPOSITORY,
                        is_oa=True,
                    ),
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    publisher, repository = work.locations or []
    # OpenAlex ranks first for locations, so its URL spelling and values stay.
    assert publisher.url == "http://doi.org/10.1002/adma.201806590/"
    assert publisher.kind is LocationKind.PUBLISHER
    assert publisher.primary is True
    assert publisher.sources == ["openalex", "crossref"]
    assert repository.sources == ["openalex"]


def test_topics_merge_per_scheme_with_their_sources(make_record):
    (work,) = fuse(
        [
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                topics=[
                    Topic(name="Pain management", scheme="mesh", id="D059408"),
                    Topic(name="Pain management", scheme="openalex-topic"),
                ],
            ),
            make_record(
                "europepmc",
                "MED:1",
                same=[DOI],
                topics=[Topic(name="pain  Management", scheme="mesh")],
            ),
        ]
    )
    assert isinstance(work, Work)

    mesh, topic = work.topics or []
    assert (mesh.scheme, mesh.id, mesh.sources) == (
        "mesh",
        "D059408",
        ["openalex", "europepmc"],
    )
    assert (topic.scheme, topic.sources) == ("openalex-topic", ["openalex"])


def test_institutions_list_each_affiliation_with_its_authors(make_record):
    twente = OrgRef(name="University of Twente", ror="006hf6230", country="NL")
    (work,) = fuse(
        [
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[
                    _person("Ada Lovelace", affiliations=[twente]),
                    _person("Alan Turing", affiliations=[OrgRef(name="Delft")]),
                    _person(
                        "Grace Hopper",
                        affiliations=[OrgRef(name="Univ. Twente", ror="006hf6230")],
                    ),
                ],
            )
        ]
    )
    assert isinstance(work, Work)

    assert [(i.org.ror or i.org.name, i.authors) for i in work.institutions] == [
        ("006hf6230", [0, 2]),
        ("Delft", [1]),
    ]
    assert work.model_dump(mode="json")["institutions"][0]["org"]["country"] == "NL"


def test_orcid_conflict_names_the_dissenting_sources(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Ana Silva", "0000-0001-5109-3700")],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[_person("Ana Silva", "0000-0002-1825-0097")],
            ),
            make_record(
                "openaire",
                "o",
                same=[DOI],
                authors=[_person("Ana Silva", "0000-0001-5109-3700")],
            ),
        ]
    )
    assert isinstance(work, Work)

    provenance = work.provenance["authors"]
    assert provenance.conflict is ConflictLevel.CONFLICT
    assert provenance.dissent == ["openalex"]


def test_author_count_mismatch_names_its_source(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Ana Silva"), _person("Bo Chen")],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[_person("Ana Silva")],
            ),
        ]
    )
    assert isinstance(work, Work)

    provenance = work.provenance["authors"]
    assert provenance.conflict is ConflictLevel.MINOR
    assert provenance.dissent == ["openalex"]


def test_common_cjk_surname_needs_full_given_names(make_record):
    # Wang plus an initial matches millions of people; only equal given
    # names align authors, and a missing given name never does.
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[_person("Wei Wang", "0000-0001-5109-3700")],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[_person("Yun Wang", "0000-0002-1825-0097")],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.authors is not None
    # Yun Wang never joins Wei Wang: the surname is too common and the given
    # names differ, so the base source's author list stands.
    assert [(p.name, p.orcid, p.orcid_sources) for p in work.authors] == [
        ("Wei Wang", "0000-0001-5109-3700", ["crossref"])
    ]
    assert work.provenance["authors"].conflict is ConflictLevel.NONE


def test_funding_bridges_fundref_and_ror_ids(make_record):
    fundref = Pid(scheme="doi", value="10.13039/501100003246")
    ror = Pid(scheme="ror", value="04jsz6e67")
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                funding=[
                    Funding(
                        funder_name="Nederlandse Organisatie voor Wetenschappelijk Onderzoek",
                        funder_ids=[fundref],
                        award="022.123.456",
                    )
                ],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                funding=[
                    Funding(
                        funder_name="NWO",
                        funder_ids=[ror],
                        award="022.123.456",
                    )
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.funding is not None
    assert [
        (entry.funder_name, entry.funder_ids, entry.sources) for entry in work.funding
    ] == [
        (
            "Nederlandse Organisatie voor Wetenschappelijk Onderzoek",
            [fundref, ror],
            ["crossref", "openalex"],
        )
    ]


def test_closed_status_with_a_repository_copy_is_green(make_record):
    def fused(*, oa_status: object, locations: list[Location]) -> object:
        (work,) = fuse(
            [
                make_record("openalex", "W1", same=[DOI], oa_status=oa_status),
                make_record(
                    "oai", "oai:1", same=[DOI], locations=locations, is_oa=True
                ),
            ]
        )
        assert isinstance(work, Work)
        return work.oa_status

    repository = Location(
        url="https://ris.utwente.nl/ws/files/1/adma.pdf",
        kind=LocationKind.REPOSITORY,
        is_oa=True,
    )
    assert fused(oa_status=OaStatus.CLOSED, locations=[repository]) is OaStatus.GREEN
    # A landing page that serves nothing does not promote.
    landing = Location(
        url="https://ris.utwente.nl/handle/1", kind=LocationKind.REPOSITORY
    )
    assert fused(oa_status=OaStatus.CLOSED, locations=[landing]) is OaStatus.CLOSED
    assert fused(oa_status=OaStatus.BRONZE, locations=[repository]) is OaStatus.BRONZE


def test_locations_upgrade_pdf_and_fill_empty_fields(make_record):
    (work,) = fuse(
        [
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                locations=[
                    Location(url="https://doi.org/10.1002/adma.201806590"),
                ],
            ),
            make_record(
                "crossref",
                "c",
                same=[DOI],
                locations=[
                    Location(
                        url="http://doi.org/10.1002/adma.201806590",
                        pdf=True,
                        host="Advanced Materials",
                    )
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    (merged,) = work.locations or []
    assert merged.sources == ["openalex", "crossref"]
    assert merged.pdf is True
    assert merged.host == "Advanced Materials"


def test_openalex_w_id_references_drop_out_when_dois_exist(make_record):
    w_only = [WorkRef(ids=[Pid(scheme="openalex", value=f"W{i}")]) for i in (1, 2)]
    records = [
        make_record("openalex", "W1", same=[DOI], references=w_only),
        make_record("crossref", "c", same=[DOI], references=[WorkRef(doi="10.1/a")]),
    ]

    (fused,) = fuse(records)
    assert isinstance(fused, Work)
    assert [ref.doi for ref in fused.references or []] == ["10.1/a"]

    # Without a DOI-bearing source the OpenAlex references stay.
    (alone,) = fuse(records[:1])
    assert isinstance(alone, Work)
    assert len(alone.references or []) == 2


def test_affiliations_and_institutions_upgrade_to_ror(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                authors=[
                    _person(
                        "Ada Lovelace",
                        affiliations=[OrgRef(name="University of Twente")],
                    ),
                    _person(
                        "Bo Chen", affiliations=[OrgRef(name="University of Twente")]
                    ),
                ],
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                authors=[
                    _person(
                        "Ada Lovelace",
                        affiliations=[
                            OrgRef(
                                name="University of Twente",
                                ror="006hf6230",
                                country="NL",
                            )
                        ],
                    )
                ],
            ),
        ]
    )
    assert isinstance(work, Work)

    assert work.authors is not None
    # OpenAlex fills Crossref's name-only affiliation with the ROR id and
    # country, for Ada; Bo keeps his name-only reference, and institutions
    # lists both under the one ROR id.
    assert [(org.ror, org.country) for org in work.authors[0].affiliations] == [
        ("006hf6230", "NL")
    ]
    assert [summary.org.ror for summary in work.institutions] == ["006hf6230"]
    assert work.institutions[0].authors == [0, 1]


def _titled(source: str, record_id: str, title: str, make_record):
    return make_record(source, record_id, same=[DOI], title=title)


def test_two_or_three_records_of_a_source_merge_and_warn(make_record):
    (work,) = fuse(
        [
            _titled("openalex", "W1", "First", make_record),
            _titled("openalex", "W2", "First", make_record),
            _titled("openalex", "W3", "Second", make_record),
            make_record("crossref", "c", same=[DOI], title="Second"),
        ]
    )
    assert isinstance(work, Work)
    # Per-source values of the merged records combine: openalex's value is
    # its first kept record's, the split record's value stays visible.
    assert work.provenance["title"].values == {
        "openalex": "First",
        "crossref": "Second",
    }
    [warning] = [w for w in work.warnings if isinstance(w, CardinalityWarning)]
    assert warning.source == "openalex"
    assert warning.count == 3
    assert warning.record_ids == ["W1", "W2", "W3"]
    assert warning.merged is True


def test_more_than_three_records_of_a_source_do_not_merge(make_record):
    (work,) = fuse(
        [
            _titled("openalex", "W1", "First", make_record),
            _titled("openalex", "W2", "Split A", make_record),
            _titled("openalex", "W3", "Split B", make_record),
            _titled("openalex", "W4", "Split C", make_record),
            make_record("crossref", "c", same=[DOI], title="First"),
        ]
    )
    assert isinstance(work, Work)
    # Only the first record donates values; the split records never win.
    assert work.title == "First"
    assert work.provenance["title"].values == {
        "openalex": "First",
        "crossref": "First",
    }
    [warning] = [w for w in work.warnings if isinstance(w, CardinalityWarning)]
    assert warning.source == "openalex"
    assert warning.count == 4
    assert warning.record_ids == ["W1", "W2", "W3", "W4"]
    assert warning.merged is False


def test_comparison_only_sources_are_shown_but_never_chosen(make_record):
    policy = FusionPolicy(comparison_only=frozenset({"scopus"}))
    (work,) = fuse(
        [
            make_record("openalex", "W1", same=[DOI], title="OpenAlex title"),
            make_record("scopus", "S2", same=[DOI], title="Scopus title"),
        ],
        policy=policy,
    )
    assert isinstance(work, Work)
    assert work.title == "OpenAlex title"
    assert work.provenance["title"].chosen == ["openalex"]
    assert work.provenance["title"].values["scopus"] == "Scopus title"


def test_sources_without_an_allowed_license_are_barred(make_record):
    policy = FusionPolicy(allowed_licenses=frozenset({"CC0-1.0"}))
    # OpenAlex documents CC0; Crossref does not, so Crossref is barred.
    (work,) = fuse(
        [
            make_record("openalex", "W1", same=[DOI], title="OpenAlex title"),
            make_record("crossref", "c", same=[DOI], title="Crossref title"),
        ],
        policy=policy,
    )
    assert isinstance(work, Work)
    assert work.title == "OpenAlex title"
    assert work.provenance["title"].chosen == ["openalex"]


def test_comparison_only_everywhere_still_reports_provenance(make_record):
    # With every source barred the field has no canonical value, but its
    # provenance entry survives with an empty ``chosen``.
    policy = FusionPolicy(comparison_only=frozenset({"openalex", "crossref"}))
    (work,) = fuse(
        [
            make_record("openalex", "W1", same=[DOI], title="OpenAlex title"),
            make_record("crossref", "c", same=[DOI], title="Crossref title"),
        ],
        policy=policy,
    )
    assert isinstance(work, Work)
    assert work.title is None
    entry = work.provenance["title"]
    assert entry.chosen == []
    assert entry.values == {"openalex": "OpenAlex title", "crossref": "Crossref title"}
    assert entry.conflict is ConflictLevel.CONFLICT
    # The disagreement reaches the discrepancy view.
    (item,) = discrepancies([work], fields=["title"])
    assert item.dissent == []
    assert item.values == entry.values


def test_followed_field_gets_provenance(make_record):
    # ``source_type`` follows ``type``; its provenance names the record that
    # won ``type`` and shows the other sources' own labels.
    (work,) = fuse(
        [
            make_record(
                "openalex", "W1", same=[DOI], type="preprint", source_type="preprint"
            ),
            make_record(
                "crossref",
                "c",
                same=[DOI],
                type="article",
                source_type="journal-article",
            ),
        ]
    )
    assert isinstance(work, Work)
    assert work.type is WorkType.ARTICLE
    assert work.source_type == "journal-article"
    entry = work.provenance["source_type"]
    assert entry.chosen == ["crossref"]
    assert entry.values == {"openalex": "preprint", "crossref": "journal-article"}
    assert entry.conflict is ConflictLevel.NONE


def test_rule_sentences_use_display_names():
    info = explain(EntityKind.WORK, "title")
    assert "OpenAlex" in info.description
    assert "openalex" not in info.description
