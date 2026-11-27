"""Verify the reviewed Hermes snapshot and install the read-only identity plugin."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile


# The local, untracked Hermes snapshot was found inside this Doers checkout;
# this is not a Hermes revision and is not used for compatibility validation.
SNAPSHOT_PARENT_DOERS_REVISION = '959ffffa9da8ca92250dd33bff4bca4642488a50'
# Original Hermes revision reported by the environment; the local snapshot has
# no Git metadata proving it came from this revision. File hashes are authoritative.
OBSERVED_ORIGINAL_HERMES_REVISION = '3b421578588243f920886e6fe79a6faa87ea026e'
SOURCE_HASHES = {
    'plugins/platforms/slack/adapter.py': '1a25d70f14ab6c9f86627dfe06c18d90ff95f0efe85e47f870a8f79a5d778098',
    'plugins/platforms/slack/plugin.yaml': '4c6ce9b5ed9d3869d16d3b02ceeb181967369e1ae6d9c97ebc6466d541c4fcae',
    'gateway/platforms/base.py': '8f5813ace60349909b00ade69fc04015059f4a6d8f12db12906de99468339919',
    'hermes_cli/plugins_context.py': 'd75a6fef102140431f68bc1a402d58977b5024ad21d5b1df284a9dad41250df4',
}
PLUGIN_NAME = 'doers-slack-runtime-identity'


def verify_snapshot(source):
    root = Path(source).resolve(strict=True)
    for relative, expected in SOURCE_HASHES.items():
        path = root / relative
        metadata = path.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode)
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
            raise ValueError('unsupported Hermes Slack snapshot')
    return root


def install(source, hermes_home, plugin_source):
    verify_snapshot(source)
    home = Path(hermes_home).resolve(strict=True)
    plugins = home / 'plugins'
    plugins.mkdir(mode=0o700, exist_ok=True)
    target = plugins / PLUGIN_NAME
    if target.exists() or target.is_symlink():
        raise ValueError('Slack runtime identity plugin already exists')
    plugin_source = Path(plugin_source).resolve(strict=True)
    if not (plugin_source / 'plugin.yaml').is_file() or not (plugin_source / '__init__.py').is_file():
        raise ValueError('Invalid Slack runtime identity plugin source')
    temporary = Path(tempfile.mkdtemp(prefix='.doers-slack-identity-', dir=plugins))
    try:
        shutil.copy2(plugin_source / 'plugin.yaml', temporary / 'plugin.yaml')
        shutil.copy2(plugin_source / '__init__.py', temporary / '__init__.py')
        os.replace(temporary, target)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--hermes-home', required=True)
    parser.add_argument('--plugin-source', required=True)
    args = parser.parse_args()
    print(install(args.source, args.hermes_home, args.plugin_source))


if __name__ == '__main__':
    main()
