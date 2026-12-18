# Fixtures for what the tests quote from pandas and changes with its version

import pandas as pd

# pandas 3 names what pandas 2 does otherwise, and words its errors otherwise.
PANDAS_3 = int(pd.__version__.split(".")[0]) >= 3

# pandas 3.1 can return the frequency it infers as an offset
# (`future.infer_freq_returns_offset`), which names some frequencies
# otherwise than the text pandas 2 and 3.0 return.
PANDAS_3_1 = tuple(int(part) for part in pd.__version__.split(".")[:2]) >= (3, 1)

# Quarters that start in January, April, July and October: pandas infers
# them as 'QS-OCT' up to 3.0 and as 'QS-JAN' from 3.1, two names of the same
# dates.
QUARTER_START = "QS-JAN" if PANDAS_3_1 else "QS-OCT"


def at_position(position: int) -> str:
    """
    Return the end of an error of `pandas.to_datetime` about one date:
    pandas 2 says where the date is (', at position 1'), pandas 3 does not.
    """
    return "" if PANDAS_3 else f", at position {position}"
