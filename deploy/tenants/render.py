"""Render tenant provisioning files in a staging directory."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from tenant_profile import add_tenant_argument, load_profile


TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
# Chief WhatsApp overlay (docs/specs/chief-whatsapp-integrations.md) inside the tenant:
# the same patched gateway files the host unit bind-mounts, and the relay socket.
# /usr/local/lib/doers-chief-whatsapp/current links to the staged release. The gateway
# module only accepts the host socket path, so the relay directory keeps it inside.
CHIEF_ENVIRONMENT = """      PYTHONPATH: /opt/chief/python:/opt/platform:/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages
      DOERS_CHIEF_WHATSAPP_SOCKET: /run/doers-chief-whatsapp/relay.sock
"""
CHIEF_VOLUMES = """      - /usr/local/lib/doers-chief-whatsapp/current/python:/opt/chief/python:ro
      - /usr/local/lib/doers-chief-whatsapp/current/gateway/run_turn.py:/opt/hermes/gateway/run_turn.py:ro
      - /usr/local/lib/doers-chief-whatsapp/current/gateway/run_turn_runner.py:/opt/hermes/gateway/run_turn_runner.py:ro
      - /usr/local/lib/doers-chief-whatsapp/current/hermes/model_tools.py:/opt/hermes/model_tools.py:ro
      - /run/doers-chief-whatsapp:/run/doers-chief-whatsapp
"""


def render(profile, output_dir, *, force=False):
    fields = dict(
        root=profile.root,
        run_dir=profile.run_dir,
        chain=profile.chain,
        network=profile.network,
        container=profile.container,
        firewall_script=profile.firewall_script,
        compose_path=profile.compose_path,
        tenant_name=profile.slug.capitalize(),
        subnet=profile.subnet,
        uid=profile.uid,
        gid=profile.gid,
        chief_environment=CHIEF_ENVIRONMENT if profile.chief_whatsapp else "",
        chief_volumes=CHIEF_VOLUMES if profile.chief_whatsapp else "",
    )
    templates = {
        "compose.yml": "compose.yml",
        "firewall.sh": "firewall.sh",
        "tmpfiles.conf": profile.tmpfiles_name,
        "tenant.service": profile.unit,
    }
    output_dir = Path(output_dir)
    destinations = {
        output_dir / output_name: (TEMPLATES_DIR / template_name).read_text(encoding="utf-8").format_map(fields)
        for template_name, output_name in templates.items()
    }
    for path in destinations:
        if path.is_dir() or (not force and os.path.lexists(path)):
            raise FileExistsError(f"output already exists: {path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as staging:
        for destination, contents in destinations.items():
            staged_file = Path(staging) / destination.name
            staged_file.write_bytes(contents.encode("utf-8"))
            if destination.name == "firewall.sh":
                staged_file.chmod(0o755)
        published = []
        try:
            for destination in destinations:
                staged_file = Path(staging) / destination.name
                if force:
                    staged_file.replace(destination)
                else:
                    # An exclusive link also refuses a concurrent writer after preflight.
                    os.link(staged_file, destination)
                    published.append((staged_file, destination))
        except OSError:
            for staged_file, destination in published:
                try:
                    if staged_file.samefile(destination):
                        destination.unlink()
                except FileNotFoundError:
                    pass
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_tenant_argument(parser)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--force", action="store_true", help="replace existing output files")
    args = parser.parse_args(argv)
    try:
        render(load_profile(args.tenant), args.output_dir, force=args.force)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
