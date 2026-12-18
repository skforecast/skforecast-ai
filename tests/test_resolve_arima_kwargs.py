# Unit test resolve_arima_kwargs

import re

import pytest

from skforecast_ai._validation import resolve_arima_kwargs
from skforecast_ai.exceptions import InvalidInputError


@pytest.mark.parametrize(
    "estimator_kwargs, seasonal_period, expected, defaulted",
    [
        (None, 12, {"order": None, "seasonal_order": None, "m": 12}, False),
        ({}, None, {"order": None, "seasonal_order": None}, False),
        (
            {"order": (1, 0, 0)},
            12,
            {"order": (1, 0, 0), "seasonal_order": (0, 0, 0), "m": 12},
            True,
        ),
        (
            {"order": [1, 0, 0]},
            None,
            {"order": (1, 0, 0), "seasonal_order": (0, 0, 0)},
            True,
        ),
        (
            {"order": [2, 1, 1], "seasonal_order": [1, 0, 0]},
            12,
            {"order": (2, 1, 1), "seasonal_order": (1, 0, 0), "m": 12},
            False,
        ),
        (
            {"order": (1, 0, 0), "seasonal_order": (0, 0, 0)},
            12,
            {"order": (1, 0, 0), "seasonal_order": (0, 0, 0), "m": 12},
            False,
        ),
        # `m` of the user goes where the default `m` is.
        (
            {"order": (1, 0, 0), "m": 4},
            12,
            {"order": (1, 0, 0), "seasonal_order": (0, 0, 0), "m": 4},
            True,
        ),
        # Automatic selection, spelled in every way it can be.
        ({"order": None}, 12, {"order": None, "seasonal_order": None, "m": 12}, False),
        (
            {"seasonal_order": None},
            12,
            {"order": None, "seasonal_order": None, "m": 12},
            False,
        ),
        (
            {"order": None, "m": 12},
            12,
            {"order": None, "seasonal_order": None, "m": 12},
            False,
        ),
        (
            {"seasonal_order": [0, 0, 0], "m": 1},
            12,
            {"order": None, "seasonal_order": (0, 0, 0), "m": 1},
            False,
        ),
        # No seasonal period: skforecast keeps `m=1`.
        (
            {"seasonal_order": [0, 0, 0]},
            None,
            {"order": None, "seasonal_order": (0, 0, 0)},
            False,
        ),
        (
            {"seasonal_order": [0, 0, 0]},
            1,
            {"order": None, "seasonal_order": (0, 0, 0), "m": 1},
            False,
        ),
        # A given seasonal order without a seasonal period (`m=1`, or no
        # `m`) is not rejected here: the constructor of `Arima` does it.
        (
            {"order": [1, 0, 0], "seasonal_order": [1, 0, 0]},
            None,
            {"order": (1, 0, 0), "seasonal_order": (1, 0, 0)},
            False,
        ),
        (
            {"order": [1, 0, 0], "seasonal_order": [1, 0, 0], "m": 1},
            12,
            {"order": (1, 0, 0), "seasonal_order": (1, 0, 0), "m": 1},
            False,
        ),
    ],
    ids=lambda dt: f"{dt}"[:45],
)
def test_resolve_arima_kwargs_output_when_orders_valid(
    estimator_kwargs, seasonal_period, expected, defaulted
):
    """
    Test that the keyword arguments the script writes keep the order of the
    defaults, hold tuples for the orders, give `seasonal_order=(0, 0, 0)`
    only to a given `order` without `seasonal_order`, and leave the
    automatic selection as it is. A given `seasonal_order` with `m=1` or
    without `m` is left to the constructor of `Arima`, which rejects it.
    """
    result, seasonal_order_defaulted = resolve_arima_kwargs(
        estimator_kwargs, seasonal_period
    )

    assert result == expected
    assert list(result) == list(expected)
    assert seasonal_order_defaulted is defaulted


def test_resolve_arima_kwargs_does_not_modify_estimator_kwargs():
    """
    Test that the keyword arguments of the plan are left as given (lists
    stay lists), since the plan records what the user asked for.
    """
    estimator_kwargs = {"order": [1, 0, 0], "seasonal_order": [1, 0, 0]}

    resolve_arima_kwargs(estimator_kwargs, 12)

    assert estimator_kwargs == {"order": [1, 0, 0], "seasonal_order": [1, 0, 0]}


@pytest.mark.parametrize(
    "estimator_kwargs, err_msg",
    [
        (
            {"seasonal_order": (1, 0, 0)},
            "`estimator_kwargs` gives `seasonal_order`=(1, 0, 0) without "
            "`order`: ForecasterStats selects the ARIMA orders automatically "
            "when `order` is None, and the selection cannot keep a given "
            "`seasonal_order`. Give `order` too (for example "
            "`order=(1, 0, 0)`) to fit the model you give, or leave out "
            "`seasonal_order` to select both orders automatically.",
        ),
        (
            {"order": None, "seasonal_order": [0, 1, 1]},
            "`estimator_kwargs` gives `seasonal_order`=(0, 1, 1) without "
            "`order`: ForecasterStats selects the ARIMA orders automatically "
            "when `order` is None, and the selection cannot keep a given "
            "`seasonal_order`. Give `order` too (for example "
            "`order=(1, 0, 0)`) to fit the model you give, or leave out "
            "`seasonal_order` to select both orders automatically.",
        ),
        (
            {"order": [1, 0, 0], "seasonal_order": None},
            "`estimator_kwargs` gives `order`=(1, 0, 0) with "
            "`seasonal_order=None`, which selects the model automatically "
            "and cannot keep `order`. Leave out `seasonal_order` for a model "
            "with that order and no seasonal component (the script writes "
            "`seasonal_order=(0, 0, 0)`), give a `seasonal_order` tuple, or "
            "leave out `order` to select both orders automatically.",
        ),
    ],
    ids=[
        "seasonal_order_without_order",
        "order_none_with_seasonal_order",
        "order_with_none",
    ],
)
def test_resolve_arima_kwargs_InvalidInputError_when_orders_cannot_be_fitted(
    estimator_kwargs, err_msg
):
    """
    Test that the mixes of None and a tuple that skforecast rejects raise an
    error that names the values given and what to pass, whatever the
    seasonal period (with and without `check_period`), and that quotes no
    default of skforecast.
    """
    for check_period in (True, False):
        with pytest.raises(InvalidInputError, match=re.escape(err_msg)) as exc_info:
            resolve_arima_kwargs(estimator_kwargs, 12, check_period=check_period)

        assert exc_info.value.field == "estimator_kwargs"


_NON_SEASONAL_CASES = [
    ({"seasonal_order": [0, 0, 0]}, 12, 12),
    ({"order": None, "seasonal_order": (0, 0, 0)}, 7, 7),
    ({"seasonal_order": (0, 0, 0), "m": 4}, None, 4),
]


@pytest.mark.parametrize(
    "estimator_kwargs, seasonal_period, m",
    _NON_SEASONAL_CASES,
    ids=lambda dt: f"{dt}",
)
def test_resolve_arima_kwargs_InvalidInputError_when_non_seasonal_order_with_period(
    estimator_kwargs, seasonal_period, m
):
    """
    Test that `seasonal_order=(0, 0, 0)` without `order` is rejected when
    the `m` the script writes (the user's or the one of the frequency) is
    above 1, with the fix that does not change what the user asked for.
    """
    err_msg = (
        f"`estimator_kwargs` gives `seasonal_order`=(0, 0, 0) without "
        f"`order`, which asks for an automatic non-seasonal model, but the "
        f"seasonal period is m={m}. Add `m=1` to select a non-seasonal model "
        f"automatically, or leave out `seasonal_order` to select the "
        f"seasonal one."
    )

    with pytest.raises(InvalidInputError, match=re.escape(err_msg)) as exc_info:
        resolve_arima_kwargs(estimator_kwargs, seasonal_period)

    assert exc_info.value.field == "estimator_kwargs"


@pytest.mark.parametrize(
    "estimator_kwargs, seasonal_period",
    [(case[0], case[1]) for case in _NON_SEASONAL_CASES],
    ids=lambda dt: f"{dt}",
)
def test_resolve_arima_kwargs_output_when_non_seasonal_order_and_period_not_checked(
    estimator_kwargs, seasonal_period
):
    """
    Test that `seasonal_order=(0, 0, 0)` without `order` passes when the
    seasonal period is not checked (`check_period=False`, as in the plan
    model, which does not know the frequency).
    """
    result, seasonal_order_defaulted = resolve_arima_kwargs(
        estimator_kwargs, seasonal_period, check_period=False
    )

    assert result["order"] is None
    assert result["seasonal_order"] == (0, 0, 0)
    assert seasonal_order_defaulted is False


@pytest.mark.parametrize(
    "estimator_kwargs, expected",
    [
        # An `m` that is not an integer (a bool, a text) is left to the
        # constructor, which rejects it with its own message.
        (
            {"seasonal_order": [0, 0, 0], "m": True},
            {"order": None, "seasonal_order": (0, 0, 0), "m": True},
        ),
        (
            {"seasonal_order": [0, 0, 0], "m": "12"},
            {"order": None, "seasonal_order": (0, 0, 0), "m": "12"},
        ),
        # So is a `seasonal_order` that is neither a tuple nor a list.
        (
            {"seasonal_order": "abc"},
            {"order": None, "seasonal_order": "abc", "m": 12},
        ),
    ],
    ids=["m_bool", "m_text", "seasonal_order_text"],
)
def test_resolve_arima_kwargs_output_when_value_is_not_an_order_or_a_period(
    estimator_kwargs, expected
):
    """
    Test that a value that is not a tuple or list of orders, or not an
    integer period, passes through unchanged and without an error of the
    plan: the check of the constructor, which runs after, rejects it.
    """
    result, seasonal_order_defaulted = resolve_arima_kwargs(estimator_kwargs, 12)

    assert result == expected
    assert seasonal_order_defaulted is False
