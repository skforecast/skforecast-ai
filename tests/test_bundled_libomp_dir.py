# Unit test _bundled_libomp_dir _macos_libomp

import importlib.util
from types import SimpleNamespace

from skforecast_ai._macos_libomp import _bundled_libomp_dir


def _patch_sklearn(monkeypatch, *locations):
    """
    Make scikit-learn a package in `locations`, or missing without them.
    """
    spec = SimpleNamespace(submodule_search_locations=[str(p) for p in locations])
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name: spec if locations else None
    )


def test_bundled_libomp_dir_is_the_directory_with_the_library(
    tmp_path, monkeypatch
):
    """
    Test that the directory `.dylibs` of scikit-learn is returned when it
    holds libomp, also with a space in its path.
    """
    directory = tmp_path / "my env" / "sklearn" / ".dylibs"
    directory.mkdir(parents=True)
    (directory / "libomp.dylib").touch()
    _patch_sklearn(monkeypatch, directory.parent)

    assert _bundled_libomp_dir() == str(directory)


def test_bundled_libomp_dir_is_none_without_the_library(tmp_path, monkeypatch):
    """
    Test that None is returned when scikit-learn is not installed, when it
    has no `.dylibs` (conda packages, Linux), when that directory has no
    libomp and when its path has a colon, which separates the directories in
    DYLD_LIBRARY_PATH.
    """
    empty = tmp_path / "empty"
    (empty / ".dylibs").mkdir(parents=True)
    colon = tmp_path / "a:b"
    (colon / ".dylibs").mkdir(parents=True)
    (colon / ".dylibs" / "libomp.dylib").touch()

    results = []
    for locations in ([], [tmp_path / "conda"], [empty], [colon]):
        _patch_sklearn(monkeypatch, *locations)
        results.append(_bundled_libomp_dir())

    assert results == [None, None, None, None]
