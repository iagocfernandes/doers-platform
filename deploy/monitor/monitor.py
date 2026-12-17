"""Check Doers host health and report changes without logging probe data."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
from http.client import HTTPException
import ipaddress
import json
import math
import os
from pathlib import Path
import pwd
import re
import socket
import ssl
import stat
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


CONFIG_PATH = Path("/etc/doers/monitor.json")
STATE_PATH = Path("/var/lib/doers-monitor/state.json")
TIMEOUT = 10
HEALTH_MAX_BYTES = 65536
REMINDER = timedelta(hours=6)
STAMP_FORMAT = "%Y%m%dT%H%M%S.%fZ"
STAMP_PATTERN = re.compile(r"[0-9]{8}T[0-9]{6}\.[0-9]{6}Z")
SLUG_PATTERN = re.compile(r"[a-z][a-z0-9-]{1,30}")
UNIT_PATTERN = re.compile(r"[a-zA-Z0-9_.@:-]+\.service")
BACKUP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
BACKUP_EXTENSIONS = {"sqlite": ".sqlite", "directory": ".tar.gz"}
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
UTC_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class InvalidConfig(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Runner:
    def __init__(self):
        self.http = build_opener(ProxyHandler({}), NoRedirect())

    def command(self, *args):
        return subprocess.run(args, capture_output=True, text=True, errors="replace",
                              timeout=TIMEOUT, check=False)

    def get(self, url, host_header):
        headers = {"Host": host_header} if host_header else {}
        try:
            with self.http.open(Request(url, headers=headers), timeout=TIMEOUT) as response:
                if response.status != 200:
                    return response.status, b""
                return response.status, response.read(HEALTH_MAX_BYTES + 1)
        except HTTPError as error:
            error.close()
            return error.code, b""

    def send(self, url, event, *, timeout):
        data = json.dumps(event).encode("utf-8")
        request = Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self.http.open(request, timeout=timeout) as response:
                return 200 <= response.status < 300
        except HTTPError as error:
            error.close()
            return False

    def now(self):
        return datetime.now(timezone.utc)

    def hostname(self):
        return socket.gethostname()

    def disk_free_percent(self, path):
        info = os.statvfs(path)
        if not info.f_blocks:
            raise OSError("zero blocks")
        return 100 * info.f_bavail / info.f_blocks

    def tls_expires_at(self, host):
        context = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=TIMEOUT) as connection:
            with context.wrap_socket(connection, server_hostname=host) as tls:
                expires = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
        return datetime.fromtimestamp(expires, timezone.utc)


@dataclass(frozen=True)
class Config:
    health_url: str
    backup_destination: Path
    deployer_status: Path
    tls_host: str
    health_host_header: str | None = None
    platform_services: tuple[str, ...] = ()
    tenants: tuple[str, ...] = ()
    disk_paths: tuple[Path, ...] = ()
    backup_max_age_hours: float = 26
    disk_min_free_percent: float = 10
    tls_min_days: float = 14
    webhook_file: Path | None = None


@dataclass(frozen=True)
class Check:
    id: str
    code: str = "ok"
    rollback: str | None = None

    @property
    def state(self):
        return "ok" if self.code == "ok" else "alert"


@contextmanager
def open_regular(path, *, dir_fd=None, private=False, root_owned=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags, dir_fd=dir_fd)
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode)
                or private and stat.S_IMODE(info.st_mode) != 0o600
                or root_owned and (info.st_uid, info.st_gid) != (0, 0)):
            raise ValueError("invalid file metadata")
        yield stream


def read_json(path, **options):
    with open_regular(path, **options) as stream:
        return json.load(stream)


def http_url(value):
    if (not isinstance(value, str) or not value.isascii()
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("invalid URL")
    parts = urlsplit(value)
    if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.netloc.endswith(":")
            or parts.port == 0 or parts.username is not None or parts.fragment):
        raise ValueError("invalid URL")
    return value


def absolute_path(value):
    if not isinstance(value, str) or not value.startswith("/") or "\0" in value:
        raise ValueError("invalid path")
    # Preserve .. because an earlier component could be a symlink.
    return Path(value)


def unique_list(value, convert):
    if not isinstance(value, list):
        raise ValueError("invalid list")
    items = tuple(convert(item) for item in value)
    if len(set(items)) != len(items):
        raise ValueError("duplicate list item")
    return items


def matching_string(value, pattern):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("invalid name")
    return value


def threshold(value, *, maximum=None):
    if (type(value) not in {int, float} or not math.isfinite(value) or value < 0
            or maximum is not None and value > maximum):
        raise ValueError("invalid threshold")
    return value


def tls_hostname(value):
    if not isinstance(value, str):
        raise ValueError("invalid TLS host")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if len(value) > 254 or not all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                for label in value.removesuffix(".").split(".")):
            raise ValueError("invalid TLS host") from None
    return value


def parse_config(data):
    if not isinstance(data, dict):
        raise ValueError("invalid configuration")
    data = data.copy()
    notify = data.pop("notify", {"kind": "journal"})
    if notify == {"kind": "journal"}:
        webhook_file = None
    elif isinstance(notify, dict) and set(notify) == {"kind", "url_file"} and notify["kind"] == "webhook":
        webhook_file = absolute_path(notify["url_file"])
    else:
        raise ValueError("invalid notification settings")
    host_header = data.pop("health_host_header", None)
    if host_header is not None:
        matching_string(host_header, re.compile(r"[!-~]+"))
    for key in ("backup_destination", "deployer_status"):
        data[key] = absolute_path(data[key])
    data["health_url"] = http_url(data["health_url"])
    data["tls_host"] = tls_hostname(data["tls_host"])
    data["platform_services"] = unique_list(
        data.get("platform_services", []), lambda unit: matching_string(unit, UNIT_PATTERN))
    data["tenants"] = unique_list(
        data.get("tenants", []), lambda slug: matching_string(slug, SLUG_PATTERN))
    data["disk_paths"] = unique_list(data.get("disk_paths", []), absolute_path)
    data["backup_max_age_hours"] = threshold(data.get("backup_max_age_hours", 26))
    data["disk_min_free_percent"] = threshold(data.get("disk_min_free_percent", 10), maximum=100)
    data["tls_min_days"] = threshold(data.get("tls_min_days", 14))
    allowed = {
        "health_url", "backup_destination", "deployer_status", "tls_host", "platform_services",
        "tenants", "disk_paths", "backup_max_age_hours", "disk_min_free_percent", "tls_min_days",
    }
    if data.keys() - allowed:
        raise ValueError("unknown configuration keys")
    return Config(**data, health_host_header=host_header, webhook_file=webhook_file)


def load_config(path):
    try:
        return parse_config(read_json(path, private=True, root_owned=True))
    except (OSError, KeyError, ValueError, OverflowError, RecursionError):
        raise InvalidConfig("config_invalid") from None


def load_webhook(path):
    if path is not None:
        try:
            with open_regular(path, private=True) as stream:
                return http_url(stream.read().strip())
        except (OSError, ValueError):
            pass
    return None


def panel_health(config, runner):
    check = "panel_health"
    try:
        status, body = runner.get(config.health_url, config.health_host_header)
        if status != 200:
            return Check(check, "panel_http_status")
        if len(body) > HEALTH_MAX_BYTES:
            return Check(check, "panel_invalid_response")
        compatible = json.loads(body)["control_protocol"]["compatible"]
        if compatible is False:
            return Check(check, "control_incompatible")
        if compatible is True or compatible is None:
            return Check(check)
    except (OSError, HTTPException):
        return Check(check, "panel_unreachable")
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    return Check(check, "panel_invalid_response")


def unit_active(unit, runner):
    check = f"unit_active:{unit}"
    try:
        result = runner.command("systemctl", "is-active", "--quiet", "--", unit)
    except (OSError, subprocess.SubprocessError):
        return Check(check, "unit_unavailable")
    return Check(check, "unit_inactive") if result.returncode else Check(check)


def tenant_container_health(slug, runner):
    check = f"tenant_container_health:{slug}"
    args = ("inspect", "--format", "{{.State.Health.Status}}", "--type", "container",
            "--", f"doers-{slug}-runtime")
    try:
        if runner is None:
            # The unit starts as root. Only inspect a validated name on the local daemon.
            result = subprocess.run(
                ("/usr/bin/docker", "--host=unix:///run/docker.sock", *args),
                env={"PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                errors="replace", timeout=TIMEOUT, check=False)
        else:
            result = runner.command("docker", *args)
    except (OSError, subprocess.SubprocessError):
        return Check(check, "container_unavailable")
    if result.returncode:
        return Check(check, "container_unavailable")
    return Check(check) if result.stdout.strip() == "healthy" else Check(check, "container_unhealthy")


def valid_manifest(manifest, stamp):
    if (not isinstance(manifest, dict) or manifest.get("format") != "doers-local-backup-v1"
            or manifest.get("created_at") != stamp):
        return False
    items = manifest.get("items")
    if not isinstance(items, list) or not items:
        return False

    names = set()
    for item in items:
        if not isinstance(item, dict):
            return False
        name, kind, filename, size, digest = (
            item.get(key) for key in ("name", "kind", "file", "size", "sha256"))
        if not isinstance(name, str) or not BACKUP_NAME.fullmatch(name) or name.casefold() in names:
            return False
        if (not isinstance(kind, str) or kind not in BACKUP_EXTENSIONS
                or filename != name + BACKUP_EXTENSIONS[kind]
                or type(size) is not int or size < 0
                or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest)):
            return False
        names.add(name.casefold())
    return True


def newest_backup(destination, now):
    fd = os.open(destination, DIRECTORY_FLAGS)
    try:
        for stamp in sorted(os.listdir(fd), reverse=True):
            if not STAMP_PATTERN.fullmatch(stamp):
                continue
            try:
                created = datetime.strptime(stamp, STAMP_FORMAT).replace(tzinfo=timezone.utc)
                if created > now:
                    continue
                backup_fd = os.open(stamp, DIRECTORY_FLAGS, dir_fd=fd)
                try:
                    manifest = read_json("manifest.json", dir_fd=backup_fd)
                finally:
                    os.close(backup_fd)
                if valid_manifest(manifest, stamp):
                    return created
            except (OSError, ValueError, RecursionError):
                continue
    finally:
        os.close(fd)
    return None


def backup_fresh(config, now):
    check = "backup_fresh"
    try:
        latest = newest_backup(config.backup_destination, now)
    except OSError:
        return Check(check, "backup_unavailable")
    if latest is None:
        return Check(check, "backup_missing")
    age_hours = (now - latest).total_seconds() / 3600
    return Check(check) if age_hours < config.backup_max_age_hours else Check(check, "backup_stale")


def utc_timestamp(value):
    matching_string(value, UTC_PATTERN)
    return datetime.fromisoformat(value[:-1] + "+00:00")


def timestamp(value):
    return value.isoformat().replace("+00:00", "Z")


def deployer_status(path):
    check = "deployer"
    try:
        data = read_json(path)
        if data["format"] != "doers-deployer-status-v1":
            raise ValueError("invalid format")
        state = data["state"]
        if state in ("idle", "running", "published"):
            return Check(check)
        if state in ("failed_needs_operator", "rejected"):
            return Check(check, state)
        if state == "rolled_back":
            commit = data["commit"]
            if commit is not None:
                matching_string(commit, re.compile(r"[0-9a-f]{40}"))
            updated = utc_timestamp(data["updated_at"])
            return Check(check, state, f"{commit}:{timestamp(updated)}")
        raise ValueError("invalid state")
    except OSError:
        return Check(check, "deployer_unavailable")
    except (ValueError, KeyError, TypeError, RecursionError):
        return Check(check, "deployer_invalid_status")


def disk_free(path, minimum, runner):
    # Use an identifier stable under list reordering without logging the path.
    suffix = hashlib.sha256(os.fsencode(path)).hexdigest()[:16]
    check = f"disk_free:{suffix}"
    try:
        free = runner.disk_free_percent(path)
    except OSError:
        return Check(check, "disk_unavailable")
    return Check(check) if free >= minimum else Check(check, "disk_low")


def tls_expiry(config, runner, now):
    check = "tls_expiry"
    try:
        expires = runner.tls_expires_at(config.tls_host)
    except (OSError, ValueError, KeyError):
        return Check(check, "tls_unavailable")
    days_left = (expires - now).total_seconds() / 86400
    return Check(check) if days_left >= config.tls_min_days else Check(check, "tls_expiring")


def collect_checks(config, runner, now, container_checks=None):
    yield panel_health(config, runner)
    units = dict.fromkeys((*config.platform_services, *(f"doers-{slug}.service" for slug in config.tenants)))
    for unit in units:
        yield unit_active(unit, runner)
    if container_checks is None:
        container_checks = (tenant_container_health(slug, runner) for slug in config.tenants)
    yield from container_checks
    yield backup_fresh(config, now)
    yield deployer_status(config.deployer_status)
    for path in config.disk_paths:
        yield disk_free(path, config.disk_min_free_percent, runner)
    yield tls_expiry(config, runner, now)


def journal(event):
    print(json.dumps(event, sort_keys=True), flush=True)


def notify(event, runner, webhook_enabled, webhook_url):
    if not webhook_enabled:
        journal(event)
        return
    if webhook_url:
        for _ in range(3):
            try:
                if runner.send(webhook_url, event, timeout=TIMEOUT):
                    return
            except Exception:
                # Transport exceptions can include the full private URL.
                pass
    journal({**event, "event": "notify_failed"})


def read_state(path):
    try:
        state = read_json(path)
    except FileNotFoundError:
        return {"version": 1, "checks": {}, "last_rollback": None}
    if (not isinstance(state, dict) or state.get("version") != 1
            or not isinstance(state.get("checks"), dict)
            or state.get("last_rollback") is not None and not isinstance(state["last_rollback"], str)):
        raise ValueError("invalid state")
    for entry in state["checks"].values():
        if not isinstance(entry, dict) or entry.get("state") not in ("ok", "alert"):
            raise ValueError("invalid state")
        utc_timestamp(entry.get("since"))
        if entry.get("notified_at") is not None:
            utc_timestamp(entry["notified_at"])
    return state


def save_state(path, state, dir_fd):
    stream = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".state-", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(state, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.fsync(dir_fd)
    finally:
        temporary.unlink(missing_ok=True)


def update_check(check, previous, last_rollback, now):
    changed = previous is None or previous["state"] != check.state
    since = timestamp(now) if changed else previous["since"]
    last_notice = None if changed else previous.get("notified_at")
    if check.rollback is not None:
        emit = check.rollback != last_rollback
    elif check.state == "ok":
        emit = changed and previous is not None
    else:
        emit = last_notice is None or now - utc_timestamp(last_notice) >= REMINDER
    entry = {"state": check.state, "since": since, "notified_at": last_notice}
    return entry, emit


def run_monitor(config, runner, state_path, webhook_url=None, *, container_checks=None):
    # Serialize reads, notifications and writes, including manual concurrent invocations.
    directory = os.open(state_path.parent, DIRECTORY_FLAGS)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        now = runner.now()
        previous = read_state(state_path)
        state = {"version": 1, "checks": {}, "last_rollback": previous.get("last_rollback")}
        host = runner.hostname()
        events = []
        for check in collect_checks(config, runner, now, container_checks):
            entry, emit = update_check(check, previous["checks"].get(check.id),
                                       state["last_rollback"], now)
            state["checks"][check.id] = entry
            if check.rollback is not None:
                state["last_rollback"] = check.rollback
            if emit:
                events.append({"host": host, "check": check.id, "state": check.state,
                               "code": check.code, "since": entry["since"]})
        for event in events:
            notify(event, runner, config.webhook_file is not None, webhook_url)
            state["checks"][event["check"]]["notified_at"] = timestamp(runner.now())
        save_state(state_path, state, directory)
        return int(any(entry["state"] == "alert" for entry in state["checks"].values()))
    finally:
        os.close(directory)


def drop_privileges(user):
    account = pwd.getpwnam(user)
    if not account.pw_uid or not account.pw_gid or os.geteuid() != 0:
        raise ValueError("invalid monitoring account")
    os.initgroups(account.pw_name, account.pw_gid)
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)


def main(argv=None, *, runner=None, state_path=STATE_PATH):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--run-as", help="drop privileges after local Docker inspection")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except InvalidConfig as error:
        journal({"event": str(error)})
        return 2
    webhook_url = load_webhook(config.webhook_file)
    container_checks = None
    if args.run_as:
        # Pass only the result of this invocation across the privilege boundary.
        # The monitor account needs neither the docker group nor a cached health file.
        container_checks = tuple(tenant_container_health(slug, None) for slug in config.tenants)
        try:
            drop_privileges(args.run_as)
        except (OSError, KeyError, ValueError):
            journal({"event": "privileges_error"})
            return 2
    try:
        return run_monitor(config, runner if runner is not None else Runner(), state_path,
                           webhook_url, container_checks=container_checks)
    except (OSError, ValueError, RecursionError):
        journal({"event": "state_error"})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
