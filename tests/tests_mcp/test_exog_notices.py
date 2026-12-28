# Unit test _exog_notices

import pytest

from skforecast_ai import ForecastingAssistant
from skforecast_ai.mcp._runtime import MAX_NOTICE_CHARS
from skforecast_ai.mcp.models import ToolNotice
from skforecast_ai.mcp.server import _exog_notices

from ..fixtures_assistant import df_categorical_exog, df_no_exog, df_single

assistant = ForecastingAssistant()
profile_exog = assistant.profile(df_single, target="sales")
profile_no_exog = assistant.profile(df_no_exog, target="sales")
profile_categorical = assistant.profile(df_categorical_exog, target="sales")
# Only a categorical exogenous column, which ForecasterStats does not read.
profile_only_categorical = assistant.profile(
    df_categorical_exog.drop(columns="promo"), target="sales"
)


def test_exog_notices_plan_that_uses_exogenous_variables():
    """
    Test that a plan that uses the exogenous columns gets a notice saying
    that `forecast` needs their future values from the user, who is asked
    for them, and that the agent never writes them.
    """
    plan = assistant.plan(profile=profile_exog, steps=10)

    notices = _exog_notices(plan, profile_exog, forecast=False)

    assert notices == [
        ToolNotice(
            source   = "plan",
            category = "FutureExogNotice",
            message  = (
                "This plan uses the exogenous columns 'promo': `forecast` "
                "needs their future values, which only the user has, in a CSV "
                "file (`exog_path`). Never write that file yourself: ask the "
                "user for it, or use `use_exog: false` and tell them those "
                "columns were left out, also when nobody can answer. The only "
                "values you may write are official holidays and what the date "
                "alone gives (weekend, day of month). To use only those "
                "columns, call `profile` again with them in `exog_columns`, "
                "then `plan` and `create_cv`, write their future values in a "
                "new file, and tell the user you wrote it."
            ),
            count    = 1,
        )
    ]


def test_exog_notices_forecast_that_leaves_them_out():
    """
    Test that a forecast of a plan with `use_exog=False` on data with
    exogenous columns gets a notice asking to say so in the answer.
    """
    plan = assistant.plan(profile=profile_exog, steps=10, use_exog=False)

    notices = _exog_notices(plan, profile_exog, forecast=True)

    assert notices == [
        ToolNotice(
            source   = "plan",
            category = "ExogLeftOutNotice",
            message  = (
                "Say in your answer that this forecast does not use the "
                "exogenous columns of the data ('promo'): its plan has "
                "`use_exog: false`."
            ),
            count    = 1,
        )
    ]


def test_exog_notices_names_five_columns_at_most():
    """
    Test that the notice names the first 5 exogenous columns and counts
    them all.
    """
    data = df_single.assign(**{f"exog_{i}": df_single["promo"] for i in range(6)})
    profile = assistant.profile(data, target="sales")
    plan = assistant.plan(profile=profile, steps=10, use_exog=False)

    notices = _exog_notices(plan, profile, forecast=True)

    assert notices[0].message == (
        "Say in your answer that this forecast does not use the exogenous "
        "columns of the data ('promo', 'exog_0', 'exog_1', 'exog_2', 'exog_3' "
        "(first 5 of 7)): its plan has `use_exog: false`."
    )


@pytest.mark.parametrize(
    "use_exog, forecast",
    [(True, True), (False, False)],
    ids=lambda dt: f"{dt}",
)
def test_exog_notices_empty_when_nothing_to_say(use_exog, forecast):
    """
    Test that a forecast that uses the exogenous variables, a plan that
    leaves them out and data without exogenous columns get no notice.
    """
    plan = assistant.plan(profile=profile_exog, steps=10, use_exog=use_exog)
    plan_no_exog = assistant.plan(profile=profile_no_exog, steps=10)

    assert _exog_notices(plan, profile_exog, forecast=forecast) == []
    assert _exog_notices(plan_no_exog, profile_no_exog, forecast=True) == []
    assert _exog_notices(plan_no_exog, profile_no_exog, forecast=False) == []


def test_exog_notices_plan_of_stats_names_only_the_numeric_columns():
    """
    Test that the notice of a ForecasterStats plan names the columns its
    script reads, the numeric ones, and leaves out the categorical column,
    while the notice of a recursive plan on the same data names both.
    """
    stats = assistant.plan(
        profile=profile_categorical, steps=10, forecaster="ForecasterStats"
    )
    recursive = assistant.plan(profile=profile_categorical, steps=10)

    notices_stats = _exog_notices(stats, profile_categorical, forecast=False)
    notices_recursive = _exog_notices(recursive, profile_categorical, forecast=False)

    assert [n.message.split(":")[0] for n in notices_stats] == [
        "This plan uses the exogenous columns 'promo'"
    ]
    assert [n.message.split(":")[0] for n in notices_recursive] == [
        "This plan uses the exogenous columns 'promo', 'weekday'"
    ]


def test_exog_notices_empty_when_the_model_reads_none_of_the_columns():
    """
    Test that a ForecasterStats plan on data whose only exogenous column is
    categorical, which its script does not read, gets no notice that asks
    for future values.
    """
    plan = assistant.plan(
        profile=profile_only_categorical, steps=10, forecaster="ForecasterStats"
    )

    assert _exog_notices(plan, profile_only_categorical, forecast=False) == []


def test_exog_notices_forecast_without_exog_names_every_exogenous_column():
    """
    Test that the notice of a forecast of a ForecasterStats plan with
    `use_exog=False` still names every exogenous column of the data, the
    categorical one too, since the answer must say which columns were left
    out.
    """
    plan = assistant.plan(
        profile=profile_categorical,
        steps=10,
        forecaster="ForecasterStats",
        use_exog=False,
    )

    notices = _exog_notices(plan, profile_categorical, forecast=True)

    assert notices == [
        ToolNotice(
            source   = "plan",
            category = "ExogLeftOutNotice",
            message  = (
                "Say in your answer that this forecast does not use the "
                "exogenous columns of the data ('promo', 'weekday'): its plan "
                "has `use_exog: false`."
            ),
            count    = 1,
        )
    ]


def test_exog_notices_long_names_do_not_cut_what_the_agent_may_write():
    """
    Test that a plan with exogenous columns of very long names shows fewer
    of them, so the notice fits in the limit of the server and keeps its
    end: the values the agent may write.
    """
    names = {f"exog_{i}_{'n' * 150}": df_single["promo"] for i in range(6)}
    data = df_single.assign(**names).drop(columns="promo")
    profile = assistant.profile(data, target="sales")
    plan = assistant.plan(profile=profile, steps=10)

    (notice,) = _exog_notices(plan, profile, forecast=False)

    assert "(first 1 of 6)" in notice.message
    assert notice.message.endswith("and tell the user you wrote it.")
    assert len(notice.message) <= MAX_NOTICE_CHARS
