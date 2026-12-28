# Unit test _left_out_notices

import warnings

import pytest

from skforecast_ai import ForecastingAssistant
from skforecast_ai.exceptions import MissingBackendWarning
from skforecast_ai.mcp.server import _left_out_notices

from ..fixtures_assistant import df_single, patch_find_spec
from ..fixtures_datasets import df_items_sales_long

assistant = ForecastingAssistant()
profile_single = assistant.profile(df_single, target="sales")
profile_multi = assistant.profile(
    df_items_sales_long, target="value", series_id_column="series"
)

SUMMARY_NOTE = (
    " In your answer, do not only say what is missing: quote the command "
    "(both if you do not know how the server was started) and the restart. The "
    "`pip install` of the `summary` does nothing for a server started with uvx."
)


def _records(*categories):
    """
    Return the records of one warning of each category.
    """
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        for category in categories:
            warnings.warn("text of the library", category)

    return records


def _patch_backend(monkeypatch, installed):
    """
    Take the backend of the default foundation model as installed or not.
    """
    monkeypatch.setattr(
        "skforecast_ai.execution.comparison.foundation_backend_installed",
        lambda info: installed,
    )


def test_left_out_notices_foundation_model(monkeypatch):
    """
    Test that the warning of the foundation model left out becomes a notice
    with the advice for pip and for uvx, and that the other warnings stay.
    """
    _patch_backend(monkeypatch, installed=False)
    records = _records(UserWarning, MissingBackendWarning)

    kept, notices = _left_out_notices(records, profile_single, None)

    assert kept == records[:1]
    assert [(n.source, n.category, n.count) for n in notices] == [
        ("runtime", "MissingDependencyNotice", 1)
    ]
    assert notices[0].message == (
        "ForecasterFoundation was left out: its default model "
        "'amazon/chronos-3-small' needs the 'chronos-forecasting>=3.0' package, "
        "which is not installed. The rows that ran are valid without it. Ask "
        "the user to install it where the server runs and to restart the "
        "server: `pip install \"chronos-forecasting>=3.0\"` in its Python "
        "environment, or `--with \"chronos-forecasting>=3.0\"` added to the "
        "uvx command that starts it." + SUMMARY_NOTE
    )


def test_left_out_notices_keeps_the_warning_when_no_candidate_was_left_out(
    monkeypatch,
):
    """
    Test that a warning that no candidate explains is kept rather than lost:
    with the foundation model among the candidates the estimators are not
    compared, so XGBoost, which is missing, leaves nothing out.
    """
    _patch_backend(monkeypatch, installed=True)
    patch_find_spec(monkeypatch, missing=["xgboost"])
    records = _records(MissingBackendWarning)

    assert _left_out_notices(records, profile_multi, None) == (records, [])


@pytest.mark.parametrize(
    "missing, packages",
    [
        ([], '"chronos-forecasting>=3.0"'),
        (["xgboost"], '"chronos-forecasting>=3.0" "xgboost"'),
    ],
    ids=["foundation", "foundation and xgboost"],
)
def test_left_out_notices_names_every_package(monkeypatch, missing, packages):
    """
    Test that with several series one notice gives one command with every
    package that is missing: that of the foundation model and, when it is
    not installed either, XGBoost.
    """
    _patch_backend(monkeypatch, installed=False)
    patch_find_spec(
        monkeypatch,
        missing   = missing,
        installed = [] if missing else ["xgboost"],
    )

    _, notices = _left_out_notices(
        _records(MissingBackendWarning), profile_multi, None
    )

    assert len(notices) == 1
    assert f"`pip install {packages}` in its Python environment" in notices[0].message
    assert ("XGBRegressor" in notices[0].message) == bool(missing)


def test_left_out_notices_empty_without_the_warning(monkeypatch):
    """
    Test that a comparison with explicit `candidates`, which does not warn
    about a missing package, gets no notice although one is missing.
    """
    _patch_backend(monkeypatch, installed=False)
    records = _records(UserWarning)

    assert _left_out_notices(records, profile_single, None) == (records, [])
