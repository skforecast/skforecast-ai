################################################################################
#                              MCP server inputs                               #
#                                                                              #
# Paths, fingerprints and text the server accepts from an agent                #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import gzip
import hashlib
import os
import re
import sys
import unicodedata
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from .._constants import COMMENT_ESCAPED_CATEGORIES
from ..exceptions import InvalidInputError
from ._errors import ServerError

if TYPE_CHECKING:
    from ..schemas.profiles import ForecastingProfile

# Any `scheme://` prefix: pandas would download it. URLs are not accepted:
# the server would fetch whatever the agent points to (server-side request
# forgery), with no timeout nor size limit, and a host that never answers
# would hold the lock of the process for every session. The agent downloads
# the file and passes its path instead.
_URL_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")

# A number written as text: the core reads a string `test_size` or
# `initial_train_size` as a date, so '2012' would be a date for the core and
# an observation count for the agent.
_NUMBER_PATTERN = re.compile(r"\s*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?\s*")

# Unicode categories of the characters that break a line or control the
# terminal: the ones `_comment_text` escapes in the scripts.
_CONTROL_CATEGORIES = COMMENT_ESCAPED_CATEGORIES

# Whether the file system opens a name in any Unicode form. On macOS an
# accented letter written as one character (NFC, what an agent writes) or as
# a letter and its accent (NFD, what a folder picker gives) is the same name.
# On Linux and Windows they are two files.
_SAME_NAME_IN_ANY_UNICODE_FORM = sys.platform == "darwin"


@dataclass(frozen=True)
class AllowedDir:
    """
    Directory the data and exogenous files must be in.

    Attributes
    ----------
    path : str
        Absolute, normalized path as configured.
    real : str
        The same path with every symbolic link resolved.
    """

    path: str
    real: str

    @classmethod
    def from_path(cls, path: str | Path) -> AllowedDir:
        """
        Resolve the directory given to `--allow-dir`.

        Parameters
        ----------
        path : str, Path
            Directory to allow. It must be an absolute path and exist: an
            empty or relative value would resolve against the directory
            the server was started in, which is not what the user set (a
            client that expands an unset variable to nothing passes an
            empty value).

        Returns
        -------
        allowed : AllowedDir
            The directory, with its links resolved.
        """

        given = os.fspath(path)
        if not given or not os.path.isabs(given):
            raise InvalidInputError(
                f"The allowed directory must be an absolute path, got "
                f"{given!r}.",
                field = "allow_dir",
            )
        absolute = os.path.normpath(os.path.abspath(given))
        if not os.path.isdir(absolute):
            raise InvalidInputError(
                f"The allowed directory {absolute!r} does not exist or is not a "
                f"directory.",
                field = "allow_dir",
            )
        return cls(path=absolute, real=os.path.realpath(absolute))

    def contains(self, path: str, real: bool = False) -> bool:
        """
        Whether a normalized absolute path is this directory or inside it.

        Parameters
        ----------
        path : str
            Normalized absolute path.
        real : bool, default False
            Whether `path` has its links resolved, so it is compared with
            the resolved directory only, and a match that depends on the
            Unicode form of the names is confirmed in the file system.

        Returns
        -------
        inside : bool
            Whether `path` is inside the directory.
        """

        if real:
            return _is_within(path, self.real) and _starts_at(path, self.real)
        return any(_is_within(path, root) for root in (self.path, self.real))


def _comparable(path: str) -> str:
    """
    Return `path` as the file system compares it, without looking at it: in
    one Unicode form on macOS and in one case on Windows.
    """

    if _SAME_NAME_IN_ANY_UNICODE_FORM:
        path = unicodedata.normalize("NFC", path)
    return os.path.normcase(path)


def _is_within(path: str, root: str) -> bool:
    """
    Whether `path` is `root` or below it, both normalized and absolute.
    """

    path, root = _comparable(path), _comparable(root)
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        # Paths on different drives (Windows).
        return False


def _starts_at(path: str, root: str) -> bool:
    """
    Whether the directory `path` goes through at the depth of `root` is
    `root` itself, for a `path` that `_is_within` found inside it.

    With the same Unicode form it is. With another one, the two directories
    are compared in the file system: macOS can mount a disk where the two
    forms are two directories, and only one of them is allowed.
    """

    ancestor = os.path.join(*Path(path).parts[: len(Path(root).parts)])
    if os.path.normcase(ancestor) == os.path.normcase(root):
        return True
    try:
        return os.path.samefile(ancestor, root)
    except OSError:
        return False


def project_dir_from_environment() -> str:
    """
    Return the project directory the client set in `CLAUDE_PROJECT_DIR`,
    for `--allow-project-dir`.

    Claude Code starts the servers of a plugin with that variable set to the
    directory of the session. The root of a file system, the home directory
    and the directories that contain it are rejected: a session opened
    there would let the server read every CSV file of the user, which is
    not a project.

    Returns
    -------
    project_dir : str
        Value of the variable, to be checked by `AllowedDir.from_path`.
    """

    given = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not given:
        raise InvalidInputError(
            "`--allow-project-dir` needs the environment variable "
            "`CLAUDE_PROJECT_DIR`, which Claude Code sets to the project of "
            "the session, and it is not set. Give the directory with "
            "`--allow-dir` instead.",
            field = "allow_project_dir",
        )
    real = os.path.realpath(given)
    home = os.path.realpath(os.path.expanduser("~"))
    # The root is checked apart: the home can be on another drive (Windows).
    if os.path.isabs(given) and (
        _is_within(home, real) or os.path.dirname(real) == real
    ):
        raise InvalidInputError(
            f"`--allow-project-dir` does not accept {given!r}: the home "
            f"directory, a directory that contains it or the root of a file "
            f"system, where the server would read every CSV file of the "
            f"user. Start the agent in the directory of the project, or "
            f"give a directory with `--allow-dir`.",
            field = "allow_project_dir",
        )
    return given


def has_control_characters(text: str) -> bool:
    """
    Whether a text holds a line break or another control character.

    Parameters
    ----------
    text : str
        Text to check.

    Returns
    -------
    found : bool
        Whether any character is in the Unicode categories Cc, Zl or Zp.
    """

    return any(unicodedata.category(char) in _CONTROL_CATEGORIES for char in text)


def _outside_hint(allowed: AllowedDir) -> str:
    """
    Hint of a path outside the allowed directory. It names who acts: told
    only to use a file inside the directory, an agent copied the file of the
    user into it without asking.
    """

    return (
        f"Stop here and answer the user, with no other tool call: the "
        f"server only reads inside {allowed.path!r}, and only the user can "
        f"copy the file there or restart the server with `--allow-dir` set "
        f"to the directory of the file. Copying or rewriting the file "
        f"yourself is not allowed, even if you can."
    )


# Extensions of the files the server reads: CSV and TSV text, plain or
# compressed with gzip, which the core reads from the extension.
CSV_SUFFIXES = (".csv", ".tsv", ".csv.gz", ".tsv.gz")
_SUFFIXES_TEXT = "'.csv', '.tsv', '.csv.gz' or '.tsv.gz'"


def _is_csv_name(path: str) -> bool:
    """
    Return whether the name of a file has one of `CSV_SUFFIXES` after a
    name: a file called just '.csv' has no extension, as before.
    """
    name = os.path.basename(path).lower()
    return name.endswith(CSV_SUFFIXES) and name not in CSV_SUFFIXES


def resolve_csv_path(raw: str, allowed: AllowedDir, field: str) -> str:
    """
    Check a path given by the agent and return the file to read.

    The path must be absolute, end in one of `CSV_SUFFIXES` and be inside
    the allowed directory. Whether it is inside is checked on the path as written,
    before looking at the file system, so a path outside the directory is
    rejected without saying whether it exists, and again once its symbolic
    links are resolved, so a link cannot lead outside. URLs are rejected.

    Parameters
    ----------
    raw : str
        Path as the agent gave it.
    allowed : AllowedDir
        Directory the file must be in.
    field : str
        Argument of the tool that holds the path, named by the errors.

    Returns
    -------
    path : str
        Absolute path of the file, with its links resolved.
    """

    if _URL_PATTERN.match(raw):
        raise ServerError(
            "URLs are not accepted: download the file into the allowed "
            "directory and pass its absolute path.",
            code    = "url_not_allowed",
            field   = field,
            details = {"path": raw},
        )
    if not raw or "\x00" in raw or has_control_characters(raw):
        raise ServerError(
            "The path is empty or holds a control character.",
            code  = "invalid_path",
            field = field,
        )
    if not os.path.isabs(raw):
        raise ServerError(
            f"The path {raw!r} is not absolute: pass the absolute path of the "
            f"file (relative paths and '~' are not expanded).",
            code    = "invalid_path",
            field   = field,
            hint    = f"The server reads CSV files inside {allowed.path!r}.",
            details = {"path": raw, "allowed_dir": allowed.path},
        )
    normalized = os.path.normpath(raw)
    if not _is_csv_name(normalized):
        raise ServerError(
            f"The path {raw!r} is not a CSV file: it must end in "
            f"{_SUFFIXES_TEXT}.",
            code    = "invalid_path",
            field   = field,
            details = {"path": raw},
        )
    if not allowed.contains(normalized):
        raise ServerError(
            f"The path {raw!r} is outside the directory the server may read.",
            code    = "path_not_allowed",
            field   = field,
            hint    = _outside_hint(allowed),
            details = {"path": raw, "allowed_dir": allowed.path},
        )
    real = os.path.realpath(normalized)
    if not allowed.contains(real, real=True) or not _is_csv_name(real):
        raise ServerError(
            f"The path {raw!r} is a link to a file outside the directory the "
            f"server may read, or to a file that is not a CSV.",
            code    = "path_not_allowed",
            field   = field,
            hint    = _outside_hint(allowed),
            details = {"path": raw, "allowed_dir": allowed.path},
        )
    if not os.path.isfile(real):
        raise ServerError(
            f"CSV file not found: {raw!r}.",
            code    = "data_not_found",
            field   = field,
            # An agent that then finds the file elsewhere copies it here.
            hint    = (
                f"If the file is in another directory, stop here and answer "
                f"the user: only they can copy it into {allowed.path!r} or "
                f"restart the server with `--allow-dir`. Copying or rewriting "
                f"it yourself is not allowed, even if you can."
            ),
            details = {"path": raw},
        )

    return real


def _decompressed_size_exceeds(path: str, max_bytes: int) -> bool:
    """
    Return whether the content of a gzip file is larger than `max_bytes`,
    decompressing it in blocks and keeping none, and stopping at the limit.
    A file that cannot be decompressed is not larger: the core reports it.
    """
    size = 0
    try:
        with gzip.open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                size += len(block)
                if size > max_bytes:
                    return True
    except (OSError, EOFError, zlib.error):
        return False

    return False


def check_file_size(path: str, max_bytes: int, field: str) -> None:
    """
    Reject a file larger than the limit of the server, before reading it.

    The limit also holds for the content of a file compressed with gzip,
    which is decompressed in blocks up to the limit: a small file that
    expands to a large one is rejected without holding it in memory.

    Parameters
    ----------
    path : str
        Path of the file, resolved by `resolve_csv_path`.
    max_bytes : int
        Largest size accepted, in bytes; 0 accepts any size.
    field : str
        Argument of the tool that holds the path.

    Returns
    -------
    None
    """

    if max_bytes == 0:
        return
    size = os.path.getsize(path)
    if size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise ServerError(
            f"The file is {size / (1024 * 1024):.1f} MB, more than the "
            f"{limit_mb} MB the server reads. Nothing was read.",
            code    = "file_too_large",
            field   = field,
            hint    = (
                "Pass a smaller file (for example the recent history only), "
                "or ask the user to restart the server with a larger "
                "`--max-file-mb` (0 for no limit)."
            ),
            details = {"size_bytes": size, "max_file_mb": limit_mb},
        )
    if path.lower().endswith(".gz") and _decompressed_size_exceeds(path, max_bytes):
        limit_mb = max_bytes // (1024 * 1024)
        raise ServerError(
            f"The file is {size / (1024 * 1024):.1f} MB compressed and more "
            f"than the {limit_mb} MB the server reads once decompressed. "
            f"Nothing was read.",
            code    = "file_too_large",
            field   = field,
            hint    = (
                "Pass a smaller file (for example the recent history only), "
                "or ask the user to restart the server with a larger "
                "`--max-file-mb` (0 for no limit)."
            ),
            details = {"size_bytes": size, "max_file_mb": limit_mb},
        )


def file_sha256(path: str) -> str:
    """
    Fingerprint of a file, to notice that it changed between two reads.

    Parameters
    ----------
    path : str
        Path of the file.

    Returns
    -------
    digest : str
        Hexadecimal SHA-256 of its bytes.
    """

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)

    return digest.hexdigest()


def check_unchanged(
    path: str,
    expected: str,
    field: str,
    profiled: bool = False,
    max_bytes: int = 0,
) -> None:
    """
    Raise `data_changed` when a file no longer has the expected fingerprint.

    Parameters
    ----------
    path : str
        Path of the file.
    expected : str
        SHA-256 the file had.
    field : str
        Argument of the tool the file came from.
    profiled : bool, default False
        Whether `expected` is the fingerprint the file had when it was
        profiled (checked before a call reads it again), rather than at the
        start of the call.
    max_bytes : int, default 0
        Largest file the server reads. A profiled file larger than it now
        changed since it was profiled (it was read then), so it is reported
        without hashing it. 0 hashes any size.

    Returns
    -------
    None
    """

    grown = profiled and max_bytes > 0 and os.path.getsize(path) > max_bytes
    if not grown and file_sha256(path) == expected:
        return
    if profiled:
        message = (
            f"The file {path!r} changed since it was profiled, so its profile "
            f"and the objects built from it no longer describe it. Nothing was "
            f"run."
        )
    else:
        message = (
            f"The file {path!r} changed while the server was using it, so the "
            f"result would not describe one version of the data. Nothing was "
            f"registered."
        )

    # The data is profiled; the future exogenous values are only read.
    if field == "data_path":
        hint = "Call `profile` again on the file as it is now."
    else:
        hint = "Call the tool again once the file no longer changes."

    raise ServerError(
        message,
        code    = "data_changed",
        field   = field,
        hint    = hint,
        details = {"path": path},
    )


def check_not_numeric_text(value: object, field: str) -> None:
    """
    Reject a number written as text, which the core would read as a date.

    Parameters
    ----------
    value : object
        Value of the argument.
    field : str
        Name of the argument.

    Returns
    -------
    None
    """

    if isinstance(value, str) and _NUMBER_PATTERN.fullmatch(value):
        raise ServerError(
            f"`{field}` is the text {value!r}: pass a number (without quotes) "
            f"for a count of observations, or an ISO 8601 date such as "
            f"'2012-01-01' for a date.",
            code  = "invalid_argument",
            field = field,
        )


def check_text_argument(value: str | list[str] | None, field: str) -> None:
    """
    Reject a column name given by the agent that holds a control character.

    Parameters
    ----------
    value : str, list of str, None
        Value of the argument.
    field : str
        Name of the argument.

    Returns
    -------
    None
    """

    from .._future_exog import _shown

    values = [value] if isinstance(value, str) else list(value or [])
    bad = [text for text in values if has_control_characters(text)]
    if bad:
        raise ServerError(
            f"`{field}` holds a line break or another control character: "
            f"{_shown(bad)}.",
            code  = "invalid_argument",
            field = field,
        )


def check_profile_names(profile: ForecastingProfile) -> None:
    """
    Reject data whose column names or series ids hold a control character.

    Those names reach the agent in the summary of every object built from
    the data, so a line break in them could be read as a new section of the
    text. The core accepts them (a spreadsheet header written with
    Alt+Enter is a valid column name), so the check is made here, on the
    names the profile records.

    Parameters
    ----------
    profile : ForecastingProfile
        Profile of the data.

    Returns
    -------
    None
    """

    from .._future_exog import _shown

    data_profile = profile.data_profile
    targets = data_profile.target
    names = [targets] if isinstance(targets, str) else list(targets)
    names += list(data_profile.series_lengths)
    names += list(data_profile.exog_columns)
    # Columns left out with `exog_columns` are named in a note of the profile.
    names += list(data_profile.unused_columns)
    names += [data_profile.date_column, data_profile.series_id_column]
    bad = list(dict.fromkeys(
        str(name) for name in names
        if name is not None and has_control_characters(str(name))
    ))
    if bad:
        raise ServerError(
            f"The data has column names or series ids with a line break or "
            f"another control character: {_shown(bad)}. The server does not "
            f"accept them, since they reach the agent as text.",
            code  = "invalid_argument",
            field = "data_path",
            hint  = "Rename those columns (or series) in the CSV file.",
        )
