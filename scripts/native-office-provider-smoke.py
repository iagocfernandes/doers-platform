"""Read-only provider status compatibility against real Hermes, in a /tmp fixture.

Run with Hermes' selected interpreter/site and trusted source available. Fixture
credentials are inert strings; no login, token refresh or inference is requested.
"""
import json
from pathlib import Path
import sys
import tempfile

from backend.provider_native import NativeProviderAdapter


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/srv/doers/steve-runtime/source')
    with tempfile.TemporaryDirectory(prefix='doers-office-provider-fixture-', dir='/tmp') as temporary:
        root = Path(temporary).resolve() / 'hermes'
        root.mkdir(mode=0o700)
        (root / 'config.yaml').write_text('model:\n  provider: openai\n  default: root-fixture-model\n')
        (root / '.env').write_text('OPENAI_API_KEY=ROOT_FIXTURE_SENTINEL\n')
        (root / '.env').chmod(0o600)
        before = (root / '.env').read_bytes()
        adapter = NativeProviderAdapter(source, sys.executable)
        for pid in ('ana', 'bia'):
            home = root / 'profiles' / pid
            home.mkdir(mode=0o700, parents=True)
            (home / 'config.yaml').write_text('model:\n  provider: openai\n  default: fixture-' + pid + '-model\n')
            (home / '.env').write_text('OPENAI_API_KEY=OWN_FIXTURE_' + pid + '\n')
            (home / '.env').chmod(0o600)
            binding = dict(hermes_home=str(home), hermes_root=str(root), profile_id=pid, home_mode='office_profile')
            observed = adapter.status(binding)
            assert observed['credential_scope'] == 'own'
            assert observed['model'] == 'fixture-' + pid + '-model'
            assert 'FIXTURE_' not in json.dumps(observed)
        home = root / 'profiles' / 'inherited'
        home.mkdir(mode=0o700)
        (home / 'config.yaml').write_text('model:\n  provider: openai-codex\n  default: inherited-fixture-model\n')
        (home / '.env').write_text('')
        (home / '.env').chmod(0o600)
        observed = adapter.status(dict(hermes_home=str(home), hermes_root=str(root), profile_id='inherited', home_mode='office_profile'))
        assert observed['status'] == 'inherited_pending' and observed['credential_scope'] == 'inherited'
        assert (root / '.env').read_bytes() == before
        print(json.dumps(dict(status='passed', independent_models=True, own_credential_scope=True,
                              inherited_pending=True, root_unchanged=True, inference=False)))


if __name__ == '__main__':
    main()
