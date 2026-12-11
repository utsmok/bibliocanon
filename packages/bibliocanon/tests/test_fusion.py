from bibliocanon import (
    ConflictLevel,
    Funding,
    FusionPolicy,
    Location,
    LocationKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    SourceMetrics,
    Topic,
    VenueRef,
    Work,
    WorkType,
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
