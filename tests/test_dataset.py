from core import data_loader, framework_content


def test_36_rows():
    assert len(data_loader.load_states()) == 36


def test_no_readiness_in_seed():
    # Authenticity guarantee: no state ships with a readiness category.
    df = data_loader.load_states()
    assert df["geospatial_readiness_category"].isna().all()


def test_corpus_nonempty():
    assert len(framework_content.as_corpus()) > 10


def test_split_multi():
    assert data_loader.split_multi("a; b; c") == ["a", "b", "c"]
    assert data_loader.split_multi(None) == []
