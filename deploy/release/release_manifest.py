"""Build and verify doers-release-v1 manifests using only committed bytes."""

import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


FORMAT = "doers-release-v1"
SOURCE_DIRS = ("backend", "dist", "deploy")
PROTOCOL_PATH = "backend/service_protocol.py"
MAX_RELEASE_SIZE = 8 * 1024 * 1024
FIELDS = {"format", "commit", "created_at", "control_protocol", "panel_image", "files"}
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
IMAGE_COMPONENT = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
PANEL_IMAGE = re.compile(rf"ghcr\.io/{IMAGE_COMPONENT}/{IMAGE_COMPONENT}@sha256:{SHA256.pattern}")


class ReleaseError(ValueError):
    """A release failure identified by a code safe to print in logs."""


def run_git(argv):
    """Run local Git and return binary stdout without exposing stderr."""
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run(argv, check=True, capture_output=True, env=env).stdout
    except (OSError, subprocess.CalledProcessError):
        raise ReleaseError("GIT_ERROR") from None


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _valid_path(path):
    if not isinstance(path, str) or "\0" in path:
        return False
    directory, separator, relative = path.partition("/")
    return (
        bool(separator)
        and directory in SOURCE_DIRS
        and all(part not in ("", ".", "..") for part in relative.split("/"))
    )


def _git_blobs(git, commit, runner):
    if not _matches(COMMIT, commit):
        raise ReleaseError("RELEASE_COMMIT")
    if runner([*git, "cat-file", "-t", commit]) != b"commit\n":
        raise ReleaseError("RELEASE_COMMIT")

    listing = runner([*git, "ls-tree", "-r", "-z", "--full-tree", commit, "--", *SOURCE_DIRS])
    blobs = {}
    for entry in listing.split(b"\0")[:-1]:
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, blob = metadata.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ReleaseError("GIT_FILE_TYPE")
        path = os.fsdecode(raw_path)
        if not _valid_path(path) or path in blobs:
            raise ReleaseError("RELEASE_PATH")
        blobs[path] = blob.decode("ascii")
    return dict(sorted(blobs.items()))


def _git_contents(repo, commit, runner, *, read_protocol=False):
    git = ["git", "-C", os.fspath(repo)]
    blobs = _git_blobs(git, commit, runner)
    files = {}
    protocol_source = None
    for path, blob in blobs.items():
        content = runner([*git, "cat-file", "blob", blob])
        files[path] = hashlib.sha256(content).hexdigest()
        if read_protocol and path == PROTOCOL_PATH:
            protocol_source = content
    return files, protocol_source


def files_from_git(repo, commit, runner=run_git):
    """Hash committed blobs with a runner that accepts argv and returns stdout bytes."""
    files, _ = _git_contents(repo, commit, runner)
    return files


@contextmanager
def _directory(path, *, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _regular_file(path, *, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode):
            raise OSError("regular file required")
        with open(fd, "rb", closefd=False) as stream:
            yield stream, metadata
    finally:
        os.close(fd)


def _hash_file(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(64 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _tree_contents(root, *, read_protocol=False):
    files = {}
    protocol_source = None

    def scan(directory, prefix):
        nonlocal protocol_source
        with os.scandir(directory) as entries:
            for entry in entries:
                path = prefix + entry.name
                mode = entry.stat(follow_symlinks=False).st_mode
                if not prefix and (entry.name not in SOURCE_DIRS or not stat.S_ISDIR(mode)):
                    raise ReleaseError("TREE_UNEXPECTED_ENTRY")
                if stat.S_ISDIR(mode):
                    with _directory(entry.name, dir_fd=directory) as child:
                        scan(child, path + "/")
                elif stat.S_ISREG(mode):
                    with _regular_file(entry.name, dir_fd=directory) as (stream, metadata):
                        if metadata.st_nlink != 1:
                            raise ReleaseError("TREE_FILE_TYPE")
                        if read_protocol and path == PROTOCOL_PATH:
                            protocol_source = stream.read()
                            files[path] = hashlib.sha256(protocol_source).hexdigest()
                        else:
                            files[path] = _hash_file(stream)
                else:
                    raise ReleaseError("TREE_FILE_TYPE")

    try:
        with _directory(Path(root)) as directory:
            scan(directory, "")
    except ReleaseError:
        raise
    except (OSError, RecursionError, ValueError):
        raise ReleaseError("TREE_READ_ERROR") from None
    return dict(sorted(files.items())), protocol_source


def files_from_tree(root):
    """Hash the regular files in a backend/dist/deploy export."""
    files, _ = _tree_contents(root)
    return files


def control_protocol_from_source(text):
    """Read the module-level integer constant without executing the source."""
    try:
        source = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        raise ReleaseError("CONTROL_PROTOCOL") from None

    values = []
    for statement in source.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
            targets = [statement.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == "CONTROL_PROTOCOL" for target in targets):
            value = statement.value
            if (isinstance(statement, ast.AugAssign) or not isinstance(value, ast.Constant)
                    or type(value.value) is not int or value.value < 1):
                raise ReleaseError("CONTROL_PROTOCOL")
            values.append(value.value)
    if len(values) != 1:
        raise ReleaseError("CONTROL_PROTOCOL")
    return values[0]


def build(repo, commit, panel_image, runner=run_git, now=None):
    """Build a manifest, optionally using an injected timezone-aware datetime."""
    if not _matches(PANEL_IMAGE, panel_image):
        raise ReleaseError("RELEASE_IMAGE")
    if now is None:
        now = datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ReleaseError("RELEASE_TIMESTAMP")
    files, protocol_source = _git_contents(repo, commit, runner, read_protocol=True)
    if protocol_source is None:
        raise ReleaseError("CONTROL_PROTOCOL")
    data = {
        "format": FORMAT,
        "commit": commit,
        "created_at": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "control_protocol": control_protocol_from_source(protocol_source),
        "panel_image": panel_image,
        "files": files,
    }
    validate(data)
    return data


def validate(data):
    if not isinstance(data, dict) or data.keys() != FIELDS or data["format"] != FORMAT:
        raise ReleaseError("RELEASE_FORMAT")
    if not _matches(COMMIT, data["commit"]):
        raise ReleaseError("RELEASE_COMMIT")
    timestamp = data["created_at"]
    if not _matches(TIMESTAMP, timestamp):
        raise ReleaseError("RELEASE_TIMESTAMP")
    try:
        datetime.fromisoformat(timestamp[:-1] + "+00:00")
    except ValueError:
        raise ReleaseError("RELEASE_TIMESTAMP") from None
    if type(data["control_protocol"]) is not int or data["control_protocol"] < 1:
        raise ReleaseError("CONTROL_PROTOCOL")
    if not _matches(PANEL_IMAGE, data["panel_image"]):
        raise ReleaseError("RELEASE_IMAGE")
    if not isinstance(data["files"], dict):
        raise ReleaseError("RELEASE_FILES")
    for path, digest in data["files"].items():
        if not _valid_path(path):
            raise ReleaseError("RELEASE_PATH")
        if not _matches(SHA256, digest):
            raise ReleaseError("RELEASE_DIGEST")


def dump(data):
    validate(data)
    serialized = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if len(serialized) > MAX_RELEASE_SIZE:
        raise ReleaseError("RELEASE_SIZE")
    return serialized


def _unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ReleaseError("RELEASE_JSON")
    return obj


def load(path):
    """Read and validate a bounded UTF-8 JSON manifest from a regular file."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise ReleaseError("RELEASE_FILE")
        with _regular_file(path) as (stream, metadata):
            if metadata.st_size > MAX_RELEASE_SIZE:
                raise ReleaseError("RELEASE_SIZE")
            content = stream.read(MAX_RELEASE_SIZE + 1)
    except OSError:
        raise ReleaseError("RELEASE_FILE") from None
    if len(content) > MAX_RELEASE_SIZE:
        raise ReleaseError("RELEASE_SIZE")
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        raise ReleaseError("RELEASE_JSON") from None
    validate(data)
    return data


def verify_tree(data, root):
    """Compare an export's exact file map and declared protocol with a release."""
    validate(data)
    files, protocol_source = _tree_contents(root, read_protocol=True)
    if files != data["files"]:
        raise ReleaseError("TREE_FILES_MISMATCH")
    if protocol_source is None or control_protocol_from_source(protocol_source) != data["control_protocol"]:
        raise ReleaseError("CONTROL_PROTOCOL")
