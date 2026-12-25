import pytest

from askmetrics import __version__, main


def test_main_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert capsys.readouterr().out == f"askmetrics {__version__}\n"
