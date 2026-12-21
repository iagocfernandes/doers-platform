"""Validated, public provisioning parameters for an isolated tenant runtime."""
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Address
import json
from pathlib import Path
import re
from typing import Union


DEFAULT_TENANT = "gustavo"
PROFILES_DIR = Path(__file__).resolve().parent / "profiles"
TENANTS_ROOT = Path("/srv/doers/tenants")
TENANT_NETWORK = IPv4Network("172.31.0.0/16")
SLUG_PATTERN = re.compile(r"[a-z][a-z0-9-]{1,30}")

# Docker image references consist of a repository, optionally a tag and/or a digest.
_REPOSITORY_COMPONENT = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
_REGISTRY_LABEL = r"[a-zA-Z0-9]+(?:-+[a-zA-Z0-9]+)*"
_REGISTRY = rf"(?:{_REGISTRY_LABEL}(?:\.{_REGISTRY_LABEL})*|\[[a-fA-F0-9:]+\])(?::[0-9]+)?"
IMAGE_PATTERN = re.compile(
    rf"(?P<name>(?:{_REGISTRY}/)?{_REPOSITORY_COMPONENT}(?:/{_REPOSITORY_COMPONENT})*)"
    r"(?::[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127})?"
    r"(?:@(?:sha256:[a-f0-9]{64}|sha384:[a-f0-9]{96}|sha512:[a-f0-9]{128}))?"
)


def _validate_slug(slug):
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        raise ValueError("slug must match ^[a-z][a-z0-9-]{1,30}$")


@dataclass(frozen=True)
class TenantProfile:
    slug: str
    uid: int
    gid: int
    subnet: Union[str, IPv4Network]
    base_image: str
    # Only the Doers tenant (Steve original, marco 8b) hosts the Chief WhatsApp overlay.
    chief_whatsapp: bool = False

    def __post_init__(self):
        _validate_slug(self.slug)
        if type(self.chief_whatsapp) is not bool:
            raise ValueError("chief_whatsapp must be a boolean")
        if type(self.uid) is not int or not 20000 <= self.uid < 2**32 - 1:
            raise ValueError("uid must be a valid Unix UID of at least 20000")
        if type(self.gid) is not int or self.gid != 987:
            raise ValueError("gid must be 987")
        if not isinstance(self.subnet, (str, IPv4Network)):
            raise ValueError("subnet must be an IPv4 network")
        try:
            subnet = IPv4Network(self.subnet)
        except ValueError:
            raise ValueError("subnet must be an IPv4 network") from None
        if subnet.prefixlen != 24 or not subnet.subnet_of(TENANT_NETWORK):
            raise ValueError("subnet must be a /24 within 172.31.0.0/16")
        object.__setattr__(self, "subnet", subnet)
        image = IMAGE_PATTERN.fullmatch(self.base_image) if isinstance(self.base_image, str) else None
        if not image or len(image["name"]) > 255:
            raise ValueError("base_image must be a valid Docker image reference")
        if self.base_image.startswith("["):
            try:
                IPv6Address(self.base_image[1:self.base_image.index("]")])
            except ValueError:
                raise ValueError("base_image must have a valid registry address") from None

    @property
    def root(self):
        return TENANTS_ROOT / self.slug

    @property
    def linux_user(self):
        return f"doers-{self.slug}"

    @property
    def run_dir(self):
        return Path("/run") / self.linux_user

    @property
    def chain(self):
        return f"DOERS-{self.slug.upper()}"

    @property
    def network(self):
        return f"doers-{self.slug}-private"

    @property
    def container(self):
        return f"{self.linux_user}-runtime"

    def catalog_image(self, commit):
        return f"{self.container}:{commit[:12]}-catalog"

    @property
    def maintenance_prefix(self):
        return f"{self.linux_user}-maint-"

    @property
    def unit(self):
        return f"doers-{self.slug}.service"

    @property
    def tmpfiles_name(self):
        return f"doers-{self.slug}.tmpfiles.conf"

    @property
    def firewall_script(self):
        return self.root / "release/deploy/tenants/firewall.sh"

    @property
    def compose_path(self):
        return self.root / "compose.yml"


def _unique_keys(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError("duplicate JSON field")
        fields[name] = value
    return fields


def _read_profile(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected a regular profile file: {path.name}")
    try:
        fields = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError):
        raise ValueError(f"unable to read profile JSON: {path.name}") from None
    required = {"slug", "uid", "gid", "subnet", "base_image"}
    if not isinstance(fields, dict) or not required <= fields.keys() <= required | {"chief_whatsapp"}:
        raise ValueError(f"profile {path.name} requires exactly slug, uid, gid, subnet and base_image")
    try:
        return TenantProfile(**fields)
    except ValueError as exc:
        raise ValueError(f"profile {path.name}: {exc}") from None


def validate_profiles(profiles_dir=PROFILES_DIR):
    """Read the catalog and reject conflicting tenant identities."""
    if profiles_dir.is_symlink() or not profiles_dir.is_dir():
        raise ValueError("profiles directory is unavailable")
    entries = [(path, _read_profile(path)) for path in sorted(profiles_dir.glob("*.json"))]
    profiles = {}
    uids = set()
    subnets = set()
    for _, profile in entries:
        if profile.slug in profiles:
            raise ValueError(f"duplicate slug in profiles: {profile.slug}")
        if profile.uid in uids:
            raise ValueError(f"duplicate uid in profiles: {profile.uid}")
        if profile.subnet in subnets:
            raise ValueError(f"duplicate subnet in profiles: {profile.subnet}")
        profiles[profile.slug] = profile
        uids.add(profile.uid)
        subnets.add(profile.subnet)
    if any(path.stem != profile.slug for path, profile in entries):
        raise ValueError("each profile filename must match its slug")
    return profiles


def load_profile(slug, profiles_dir=PROFILES_DIR):
    _validate_slug(slug)
    profiles = validate_profiles(profiles_dir)
    if slug not in profiles:
        raise ValueError(f"unknown tenant: {slug}")
    return profiles[slug]


def add_tenant_argument(parser):
    parser.add_argument("--tenant", default=DEFAULT_TENANT, help="tenant profile slug (default: %(default)s)")
