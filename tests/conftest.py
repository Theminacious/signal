import pandas as pd
import pytest

from core.models import Source
from core.schema import prepare


@pytest.fixture
def make_dataset():
    def build(rows, name="fixture.csv", kind="Brand performance"):
        frame = pd.DataFrame(rows)
        frame.index = pd.Index(range(2, len(frame) + 2), name="_source_row")
        return prepare(Source("fixture", name, frame, kind))
    return build
