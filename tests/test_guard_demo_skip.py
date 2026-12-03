"""DELIBERATE GUARD CHECK (issue #1): this skipped test must make CI fail. Removed next commit."""

import pytest


@pytest.mark.skip(reason="deliberate: proves CI fails when a test is skipped")
def test_deliberately_skipped() -> None:
    pass
