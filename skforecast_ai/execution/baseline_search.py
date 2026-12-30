################################################################################
#                              Baseline search                                 #
#                                                                              #
# Choice of the baseline of ForecastingAssistant.compare() on its folds        #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import math
import pandas as pd
from skforecast.model_selection import TimeSeriesFold

from ..profiling.data_profile import compact_dates_as_text
from ..recommendation import BaselineOption
from ..rendering.backtesting import render_baseline_search
from ..schemas import DataProfile, ForecastPlan
from ._exec import exec_rendered


def search_baseline(
    data: pd.DataFrame,
    profile: DataProfile,
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    options: list[BaselineOption],
    metric: str,
) -> tuple[BaselineOption | None, list[BaselineOption]]:
    """
    Backtest several baselines on the folds of a comparison and choose the
    one with the lowest error.

    Parameters
    ----------
    data : pandas DataFrame
        Data of the comparison.
    profile : DataProfile
        Profile of the data.
    plan : ForecastPlan
        Plan of the baseline, as the comparison builds it.
    cv : TimeSeriesFold
        Shared strategy, as the backtest of the baseline runs it.
    options : list of BaselineOption
        Baselines to try, from the simplest to the least simple.
    metric : str
        Metric that ranks the comparison.

    Returns
    -------
    best : BaselineOption, None
        Baseline with the lowest error, the simplest one on a tie. None
        when no error is a finite number.
    measured : list of BaselineOption
        Baselines with a finite error, those `best` is chosen among, in the
        order of `options`.
    """

    rendered = render_baseline_search(
        plan       = plan,
        profile    = profile,
        cv         = cv,
        param_grid = [
                         {"alias": option.name, **option.forecaster_kwargs}
                         for option in options
                     ],
        metric     = metric,
    )
    namespace = exec_rendered(
        rendered.executable,
        {"data": compact_dates_as_text(data, profile.date_column).copy()},
        "<baseline search>",
    )
    results = namespace["results"]
    # A configuration that fails is not in the table: skforecast skips it
    # with a warning.
    errors = dict(zip(results["alias"], results[metric])) if len(results) else {}
    measured = [
        (option, float(errors[option.name]))
        for option in options
        if option.name in errors and math.isfinite(errors[option.name])
    ]
    if not measured:
        return None, []

    best, best_error = measured[0]
    for option, error in measured[1:]:
        # The options go from the simplest, which wins a tie. Averaging equal
        # values can change their last digit, which is a tie too.
        if error < best_error and not math.isclose(error, best_error, rel_tol=1e-9):
            best, best_error = option, error

    return best, [option for option, _ in measured]
