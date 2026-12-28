# Unit test _observed_exog_notices

import pytest

from skforecast_ai import ForecastingAssistant
from skforecast_ai.mcp._runtime import MAX_NOTICE_CHARS
from skforecast_ai.mcp.server import _observed_exog_notices

from ..fixtures_assistant import df_categorical_exog, df_no_exog, df_single

assistant = ForecastingAssistant()
profile_exog = assistant.profile(df_single, target="sales")
profile_no_exog = assistant.profile(df_no_exog, target="sales")
profile_categorical = assistant.profile(df_categorical_exog, target="sales")
# Only a categorical exogenous column, which ForecasterStats does not read.
profile_only_categorical = assistant.profile(
    df_categorical_exog.drop(columns="promo"), target="sales"
)


@pytest.mark.parametrize("run", ["backtest", "compare", "forecast"])
def test_observed_exog_notices_empty_when_no_model_reads_exog(run):
    """
    Test that there is no notice for a plan with `use_exog=False`, for data
    without exogenous columns, for a ForecasterStats plan on data whose only
    exogenous column is categorical, which its script does not read, nor
    for the baseline.
    """
    without_exog = assistant.plan(profile=profile_exog, steps=10, use_exog=False)
    no_columns = assistant.plan(profile=profile_no_exog, steps=10)
    stats = assistant.plan(
        profile=profile_only_categorical, steps=10, forecaster="ForecasterStats"
    )
    baseline = assistant.plan(
        profile=profile_exog, steps=10, forecaster="ForecasterEquivalentDate"
    )

    assert _observed_exog_notices({"a": without_exog}, profile_exog, run) == []
    assert _observed_exog_notices({"a": no_columns}, profile_no_exog, run) == []
    assert _observed_exog_notices({"a": stats}, profile_only_categorical, run) == []
    assert _observed_exog_notices({"a": baseline}, profile_exog, run) == []


def test_observed_exog_notices_names_only_the_columns_the_model_reads():
    """
    Test that the notice of a ForecasterStats plan names the numeric column
    it reads and not the categorical one, and that of a comparison with a
    recursive plan, which reads both, names the two rows and both columns.
    """
    stats = assistant.plan(
        profile=profile_categorical, steps=10, forecaster="ForecasterStats"
    )
    recursive = assistant.plan(profile=profile_categorical, steps=10)

    backtest = _observed_exog_notices(
        {"backtest": stats}, profile_categorical, "backtest"
    )
    compare = _observed_exog_notices(
        {"stats": stats, "ml": recursive}, profile_categorical, "compare"
    )

    assert backtest[0].message.startswith(
        "The error of this backtest was measured with the actual values of the "
        "exogenous columns 'promo': it holds"
    )
    # Every row that ran reads some column, so there are no other rows.
    assert compare[0].message.startswith(
        "The errors of the rows 'stats', 'ml' were measured with the actual "
        "values of the exogenous columns they read ('promo', 'weekday'): they "
        "hold for a forecast of the future only if those values will be known "
        "when it is made. Give that condition with the error"
    )


def test_observed_exog_notices_names_five_columns_at_most():
    """
    Test that the notice names the first 5 exogenous columns and counts
    them all.
    """
    data = df_single.assign(**{f"exog_{i}": df_single["promo"] for i in range(6)})
    profile = assistant.profile(data, target="sales")
    plan = assistant.plan(profile=profile, steps=10)

    notices = _observed_exog_notices({"forecast": plan}, profile, "forecast")

    assert (
        "the exogenous columns 'promo', 'exog_0', 'exog_1', 'exog_2', 'exog_3' "
        "(first 5 of 7): it holds"
    ) in notices[0].message


def test_observed_exog_notices_fits_in_a_notice_when_names_are_long():
    """
    Test that a comparison of many candidates with long names, on columns
    with long names, names fewer of both, so the end of the notice, which
    says what to do, is never cut.
    """
    names = [f"exogenous_column_with_a_long_name_{i}" + "x" * 30 for i in range(6)]
    data = df_single.assign(**{name: df_single["promo"] for name in names})
    profile = assistant.profile(data, target="sales")
    plan = assistant.plan(profile=profile, steps=10)
    plans = {f"candidate_with_a_long_name_{i}" + "x" * 30: plan for i in range(8)}

    message = _observed_exog_notices(plans, profile, "compare")[0].message

    assert len(message) <= MAX_NOTICE_CHARS
    assert "(first 3 of 8)" in message
    assert "(first 3 of 7)" in message
    assert message.endswith("and `use_exog: false` in the `config` of each one.")


@pytest.mark.parametrize("run", ["backtest", "compare", "forecast"])
def test_observed_exog_notices_never_offers_to_write_the_values(run):
    """
    Test that the notice states a condition: it does not say that the error
    of the forecast will be larger, nor offers to write, estimate or
    forecast the future values.
    """
    plan = assistant.plan(profile=profile_exog, steps=10)

    message = _observed_exog_notices({"a": plan}, profile_exog, run)[0].message

    for word in ("larger", "worse", "optimistic", "write", "estimate", "file"):
        assert word not in message
