# Unit test resolve_csv_path

import os
import re
import sys
import unicodedata
import pytest

from skforecast_ai.mcp import _inputs
from skforecast_ai.mcp._errors import ServerError
from skforecast_ai.mcp._inputs import AllowedDir, resolve_csv_path

from .fixtures_mcp import accented_dir


def _layout(tmp_path):
    """
    Build an allowed directory with a CSV file, a directory outside it with
    another CSV file, and return them.
    """
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    (allowed / "data.csv").write_text("date,y\n2020-01-01,1\n")
    (outside / "secret.csv").write_text("date,y\n2020-01-01,1\n")

    return allowed, outside


def test_resolve_csv_path_output_when_file_inside_allowed_dir(tmp_path):
    """
    Test that an absolute path of a CSV file inside the allowed directory is
    returned with its links resolved, also when written with '..' that stays
    inside, and with an upper-case extension.
    """
    allowed, _ = _layout(tmp_path)
    (allowed / "UPPER.CSV").write_text("date,y\n2020-01-01,1\n")
    allowed_dir = AllowedDir.from_path(allowed)

    path = resolve_csv_path(str(allowed / "data.csv"), allowed_dir, "data_path")
    dotted = resolve_csv_path(
        str(allowed / "sub" / ".." / "data.csv"), allowed_dir, "data_path"
    )
    upper = resolve_csv_path(str(allowed / "UPPER.CSV"), allowed_dir, "data_path")

    assert path == os.path.realpath(allowed / "data.csv")
    assert dotted == path
    assert upper == os.path.realpath(allowed / "UPPER.CSV")


@pytest.mark.parametrize(
    "raw, code",
    [
        ("https://example.org/data.csv", "url_not_allowed"),
        ("file:///etc/data.csv", "url_not_allowed"),
        ("s3://bucket/data.csv", "url_not_allowed"),
        ("data.csv", "invalid_path"),
        ("~/data.csv", "invalid_path"),
        ("", "invalid_path"),
        ("/tmp/da\x00ta.csv", "invalid_path"),
        ("/tmp/da\nta.csv", "invalid_path"),
        ("/tmp/data.txt", "invalid_path"),
        ("/tmp/data.csv.bz2", "invalid_path"),
    ],
    ids=lambda dt: f"raw: {dt!r}",
)
def test_resolve_csv_path_ServerError_when_path_is_not_an_absolute_csv(
    tmp_path, raw, code
):
    """
    Test that URLs, relative paths, paths with a control character and paths
    that do not end in '.csv' are rejected with their code, naming the field.
    """
    allowed, _ = _layout(tmp_path)

    with pytest.raises(ServerError) as excinfo:
        resolve_csv_path(raw, AllowedDir.from_path(allowed), "data_path")

    assert excinfo.value.code == code
    assert excinfo.value.field == "data_path"


@pytest.mark.parametrize(
    "relative",
    ["../outside/secret.csv", "../outside/missing.csv", "../../etc/passwd.csv"],
    ids=lambda dt: f"relative: {dt}",
)
def test_resolve_csv_path_ServerError_when_path_outside_allowed_dir(tmp_path, relative):
    """
    Test that a path outside the allowed directory is rejected with
    `path_not_allowed` whether the file exists or not, so the error does not
    tell an agent which files exist outside.
    """
    allowed, _ = _layout(tmp_path)
    raw = str(allowed) + os.sep + relative

    with pytest.raises(
        ServerError,
        match=re.escape(
            f"The path {raw!r} is outside the directory the server may read."
        ),
    ) as excinfo:
        resolve_csv_path(raw, AllowedDir.from_path(allowed), "exog_path")

    assert excinfo.value.code == "path_not_allowed"
    assert excinfo.value.field == "exog_path"
    assert excinfo.value.hint == (
        f"Stop here and answer the user, with no other tool call: the "
        f"server only reads inside {str(allowed)!r}, and only the user can "
        f"copy the file there or restart the server with `--allow-dir` set "
        f"to the directory of the file. Copying or rewriting the file "
        f"yourself is not allowed, even if you can."
    )
    assert excinfo.value.details == {"path": raw, "allowed_dir": str(allowed)}


@pytest.mark.parametrize(
    "raw", ["data.csv", "sub/data.csv", "~/data.csv"], ids=lambda dt: f"raw: {dt}"
)
def test_resolve_csv_path_relative_path_names_the_allowed_dir(tmp_path, raw):
    """
    Test that the error of a relative path names the directory the server
    reads, in its hint and its details, so the agent can build the absolute
    path without searching the file system.
    """
    allowed, _ = _layout(tmp_path)

    with pytest.raises(ServerError) as excinfo:
        resolve_csv_path(raw, AllowedDir.from_path(allowed), "data_path")

    assert excinfo.value.code == "invalid_path"
    assert excinfo.value.hint == (
        f"The server reads CSV files inside {str(allowed)!r}."
    )
    assert excinfo.value.details == {"path": raw, "allowed_dir": str(allowed)}


def test_resolve_csv_path_ServerError_when_symlink_points_outside(tmp_path):
    """
    Test that a link inside the allowed directory to a file outside it, or
    to a file that is not a CSV, is rejected with `path_not_allowed`.
    """
    allowed, outside = _layout(tmp_path)
    (allowed / "secret.txt").write_text("date,y\n2020-01-01,1\n")
    os.symlink(outside / "secret.csv", allowed / "link.csv")
    os.symlink(allowed / "secret.txt", allowed / "text.csv")
    allowed_dir = AllowedDir.from_path(allowed)

    for name in ("link.csv", "text.csv"):
        with pytest.raises(ServerError) as excinfo:
            resolve_csv_path(str(allowed / name), allowed_dir, "data_path")
        assert excinfo.value.code == "path_not_allowed"


def test_resolve_csv_path_ServerError_when_file_not_found(tmp_path):
    """
    Test that a missing file, or a directory, inside the allowed directory
    is `data_not_found`, with a hint that stops the agent from copying the
    file there when it finds it somewhere else.
    """
    allowed, _ = _layout(tmp_path)
    (allowed / "folder.csv").mkdir()
    allowed_dir = AllowedDir.from_path(allowed)

    for name in ("missing.csv", "folder.csv"):
        with pytest.raises(ServerError) as excinfo:
            resolve_csv_path(str(allowed / name), allowed_dir, "data_path")
        assert excinfo.value.code == "data_not_found"
        assert excinfo.value.hint == (
            f"If the file is in another directory, stop here and answer the "
            f"user: only they can copy it into {str(allowed)!r} or restart "
            f"the server with `--allow-dir`. Copying or rewriting it yourself "
            f"is not allowed, even if you can."
        )


@pytest.mark.parametrize(
    "name",
    ["a.csv", "a.tsv", "a.csv.gz", "a.tsv.gz", "A.TSV", "B.Csv.GZ", "c.TSV.gz"],
    ids=lambda dt: f"name: {dt}",
)
def test_resolve_csv_path_output_when_suffix_is_csv_tsv_or_gzip(tmp_path, name):
    """
    Test that a file ending in '.csv', '.tsv', '.csv.gz' or '.tsv.gz', in any
    case, inside the allowed directory is accepted and returned with its
    links resolved.
    """
    allowed, _ = _layout(tmp_path)
    (allowed / name).write_text("date,y\n2020-01-01,1\n")

    result = resolve_csv_path(
        str(allowed / name), AllowedDir.from_path(allowed), "data_path"
    )

    assert result == os.path.realpath(allowed / name)


@pytest.mark.parametrize(
    "name",
    [
        "data.txt",
        "data.parquet",
        "data.xlsx",
        "data.gz",
        "data.csv.bz2",
        "data.csv.zip",
        "data.tsv.xz",
        "data.csv.gz.bak",
        "data.gz.csv.txt",
        ".csv",
        ".tsv",
        ".csv.gz",
        ".tsv.gz",
    ],
    ids=lambda dt: f"name: {dt}",
)
def test_resolve_csv_path_ServerError_when_suffix_is_not_csv_tsv_or_gzip(
    tmp_path, name
):
    """
    Test that other extensions, a '.gz' that is not of a CSV or TSV, other
    compressions, and a file whose whole name is an extension are rejected
    with `invalid_path` and a message that lists the four suffixes.
    """
    allowed, _ = _layout(tmp_path)
    (allowed / name).write_text("date,y\n2020-01-01,1\n")
    raw = str(allowed / name)

    with pytest.raises(ServerError) as excinfo:
        resolve_csv_path(raw, AllowedDir.from_path(allowed), "data_path")

    assert excinfo.value.code == "invalid_path"
    assert excinfo.value.field == "data_path"
    assert str(excinfo.value) == (
        f"The path {raw!r} is not a CSV file: it must end in '.csv', '.tsv', "
        f"'.csv.gz' or '.tsv.gz'."
    )
    assert excinfo.value.details == {"path": raw}


def test_resolve_csv_path_checks_the_real_path_of_a_link_to_a_compressed_file(
    tmp_path,
):
    """
    Test that a link named '.csv.gz' to a file that is not a CSV, or outside
    the allowed directory, is `path_not_allowed`, and that a link to a
    '.csv.gz' file inside is accepted and resolved.
    """
    allowed, outside = _layout(tmp_path)
    (allowed / "notes.txt").write_text("date,y\n2020-01-01,1\n")
    (allowed / "real.csv.gz").write_bytes(b"")
    (outside / "secret.csv.gz").write_bytes(b"")
    os.symlink(allowed / "notes.txt", allowed / "text.csv.gz")
    os.symlink(outside / "secret.csv.gz", allowed / "link.csv.gz")
    os.symlink(outside / "secret.csv", allowed / "link.tsv")
    os.symlink(allowed / "real.csv.gz", allowed / "alias.csv")
    allowed_dir = AllowedDir.from_path(allowed)

    for name in ("text.csv.gz", "link.csv.gz", "link.tsv"):
        with pytest.raises(ServerError) as excinfo:
            resolve_csv_path(str(allowed / name), allowed_dir, "data_path")
        assert excinfo.value.code == "path_not_allowed"
    result = resolve_csv_path(str(allowed / "alias.csv"), allowed_dir, "data_path")

    assert result == os.path.realpath(allowed / "real.csv.gz")



@pytest.mark.parametrize("field", ["data_path", "exog_path"])
@pytest.mark.parametrize(
    "allowed_form, path_form",
    [("NFD", "NFC"), ("NFC", "NFD"), ("NFC", "NFC"), ("NFD", "NFD")],
    ids=lambda dt: f"{dt}",
)
def test_resolve_csv_path_output_when_unicode_forms_differ(
    tmp_path, monkeypatch, allowed_form, path_form, field
):
    """
    Test that, where the file system opens a name in any Unicode form
    (macOS), a file inside the allowed directory is accepted when the two
    paths write the accents in different forms, also in a subdirectory, and
    that a missing file is `data_not_found` and not `path_not_allowed`.
    """
    paths = accented_dir(tmp_path, monkeypatch)
    (paths["NFD"] / "sub").mkdir()
    for name in ("data.csv", "sub/data.csv"):
        (paths["NFD"] / name).write_text("date,y\n2020-01-01,1\n")
    allowed_dir = AllowedDir.from_path(paths[allowed_form])

    for name in ("data.csv", "sub/data.csv"):
        result = resolve_csv_path(str(paths[path_form] / name), allowed_dir, field)
        assert os.path.samefile(result, paths["NFD"] / name)
    with pytest.raises(ServerError) as excinfo:
        resolve_csv_path(str(paths[path_form] / "missing.csv"), allowed_dir, field)

    assert excinfo.value.code == "data_not_found"


def test_resolve_csv_path_ServerError_when_outside_in_another_unicode_form(
    tmp_path, monkeypatch
):
    """
    Test that comparing the paths in any Unicode form does not open the
    parent of the allowed directory, a sibling whose name starts like it, or
    a file reached with '..'.
    """
    paths = accented_dir(tmp_path, monkeypatch)
    sibling = tmp_path / (paths["NFC"].name + " 2")
    sibling.mkdir()
    for directory in (tmp_path, sibling):
        (directory / "secret.csv").write_text("date,y\n2020-01-01,1\n")
    allowed_dir = AllowedDir.from_path(paths["NFD"])

    for raw in (
        tmp_path / "secret.csv",
        sibling / "secret.csv",
        paths["NFC"] / ".." / "secret.csv",
    ):
        with pytest.raises(ServerError) as excinfo:
            resolve_csv_path(str(raw), allowed_dir, "data_path")
        assert excinfo.value.code == "path_not_allowed"


def test_resolve_csv_path_ServerError_when_link_outside_in_another_unicode_form(
    tmp_path, monkeypatch
):
    """
    Test that a link inside the allowed directory to a file outside it is
    still `path_not_allowed` when the path is written in another form.
    """
    names = {
        form: unicodedata.normalize(form, "Previsi\u00f3n") for form in ("NFC", "NFD")
    }
    allowed = tmp_path / names["NFD"]
    allowed.mkdir()
    if sys.platform != "darwin":
        os.symlink(allowed, tmp_path / names["NFC"])
        monkeypatch.setattr(_inputs, "_SAME_NAME_IN_ANY_UNICODE_FORM", True)
    (tmp_path / "secret.csv").write_text("date,y\n2020-01-01,1\n")
    os.symlink(tmp_path / "secret.csv", allowed / "link.csv")
    raw = str(tmp_path / names["NFC"] / "link.csv")

    with pytest.raises(
        ServerError,
        match=re.escape(
            f"The path {raw!r} is a link to a file outside the directory the "
            f"server may read, or to a file that is not a CSV."
        ),
    ) as excinfo:
        resolve_csv_path(raw, AllowedDir.from_path(allowed), "data_path")

    assert excinfo.value.code == "path_not_allowed"


@pytest.mark.skipif(
    sys.platform == "darwin", reason="macOS cannot hold both directories."
)
@pytest.mark.parametrize("any_form", [False, True], ids=lambda dt: f"any_form: {dt}")
def test_resolve_csv_path_ServerError_when_unicode_forms_are_two_directories(
    tmp_path, monkeypatch, any_form
):
    """
    Test that when the two forms name two different directories the other one
    is `path_not_allowed`: on Linux and Windows, where they always do, and on
    macOS with a disk that tells them apart, since the directory itself is
    compared and not only its name.
    """
    names = [unicodedata.normalize(form, "Previsi\u00f3n") for form in ("NFC", "NFD")]
    for name in names:
        (tmp_path / name).mkdir()
        (tmp_path / name / "data.csv").write_text("date,y\n2020-01-01,1\n")
    if any_form:
        monkeypatch.setattr(_inputs, "_SAME_NAME_IN_ANY_UNICODE_FORM", True)

    for allowed, other in (names, names[::-1]):
        with pytest.raises(ServerError) as excinfo:
            resolve_csv_path(
                str(tmp_path / other / "data.csv"),
                AllowedDir.from_path(tmp_path / allowed),
                "data_path",
            )
        assert excinfo.value.code == "path_not_allowed"
