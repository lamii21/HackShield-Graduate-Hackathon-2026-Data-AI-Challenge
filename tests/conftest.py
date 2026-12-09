import pytest

from vericlaim import intake, pipeline


@pytest.fixture(scope="session")
def synthetic():
    return intake.load_synthetic_claims()


@pytest.fixture(scope="session")
def results(synthetic):
    return {cid: pipeline.process(raw) for cid, raw in synthetic.items()}
