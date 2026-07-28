from MongoDBAPI.provenance import GenerationDependency


def test_generation_dependency_retains_all_pipeline_revisions() -> None:
    dependency = GenerationDependency(
        ner_commit="ner-full-commit",
        opa_commit="opa-full-commit",
        gta_commit="gta-full-commit",
        haiu_commit="haiu-full-commit",
    )

    assert dependency.model_dump(exclude_none=True) == {
        "ner_commit": "ner-full-commit",
        "opa_commit": "opa-full-commit",
        "gta_commit": "gta-full-commit",
        "haiu_commit": "haiu-full-commit",
    }


def test_generation_dependency_omits_unknown_revisions() -> None:
    dependency = GenerationDependency(ner_commit="ner-full-commit")

    assert dependency.model_dump(exclude_none=True) == {"ner_commit": "ner-full-commit"}
