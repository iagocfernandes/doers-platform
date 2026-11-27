"""Hermes 0.23.1 inventory parity in disposable profile homes.

The test runs the installed Hermes source in a child interpreter.  It never
opens a user's Hermes home or starts a scheduler: both profiles and their
external skill roots are created beneath ``TemporaryDirectory``.

Run:
  /private/tmp/doers-frente-f-venv/bin/python -m unittest \
    backend.test_hermes_native_inventory
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get(
    'DOERS_HERMES_RUNTIME',
    '/Users/iagoamorim/Projects/doers/.local/frente-b-whatsapp-permissoes/.local/hermes-v0.23.1'))
RUNTIME_DEPS = Path(os.environ.get('DOERS_HERMES_DEPS', '/private/tmp/doers-revisao-hermes.VZunKJ'))
TEST_PYTHON = Path(os.environ.get('DOERS_HERMES_PYTHON', '/private/tmp/doers-frente-f-venv/bin/python'))
CAN_RUN_NATIVE = RUNTIME.is_dir() and RUNTIME_DEPS.is_dir() and TEST_PYTHON.is_file()


def write_skill(root, directory, *, name, description):
    path = root / directory
    path.mkdir(parents=True)
    (path / 'SKILL.md').write_text(
        f'---\nname: {name}\ndescription: {description}\n---\n# {name}\n', encoding='utf-8')


@unittest.skipUnless(CAN_RUN_NATIVE, 'Hermes 0.23.1 test runtime is not installed')
class HermesNativeInventoryTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def profile(self, identifier, *, disabled=False, whatsapp_disabled=False):
        home = self.root / identifier
        external = self.root / f'{identifier}-external'
        # The local copy must win.  ``outside-*`` represents a skill installed
        # outside Doers through the Hermes-recognized external_dirs source.
        write_skill(home / 'skills', 'shared', name='shared', description=f'{identifier} local winner')
        write_skill(external, 'shared', name='shared', description=f'{identifier} external loser')
        write_skill(external, f'outside-{identifier}', name=f'outside-{identifier}', description='External only')
        disabled_text = '  disabled: [shared]\n' if disabled else ''
        platform_disabled_text = (
            f'  platform_disabled:\n    whatsapp: [outside-{identifier}]\n'
            if whatsapp_disabled else '')
        (home / 'config.yaml').write_text(
            f'skills:\n  external_dirs:\n    - {external}\n{disabled_text}{platform_disabled_text}', encoding='utf-8')
        return home

    def inventory(self, home):
        # A fresh process per profile is intentional: Hermes caches discovery,
        # so this proves a profile cannot inherit another profile's catalog.
        program = """
import json
from backend.processes import process_payload
from tools.skills_tool import clear_skills_cache, find_all_skills
clear_skills_cache()
all_skills = find_all_skills(skip_disabled=True)
clear_skills_cache()
active_skills = find_all_skills(skip_disabled=False)
payload = process_payload(__import__('pathlib').Path(__import__('os').environ['HERMES_HOME']))
print(json.dumps({'all': all_skills, 'active': active_skills, 'payload': payload}))
"""
        environment = os.environ | {
            'HERMES_HOME': str(home),
            'PYTHONPATH': os.pathsep.join((str(PROJECT), str(RUNTIME), str(RUNTIME_DEPS))),
        }
        result = subprocess.run(
            [str(TEST_PYTHON), '-c', program], cwd=PROJECT, env=environment,
            text=True, capture_output=True, check=True)
        return json.loads(result.stdout)

    def sequential_payloads(self, ambient_home, *homes):
        """Call the Doers inventory repeatedly in one Hermes interpreter."""
        program = """
import json
import os
from pathlib import Path
from backend.processes import process_payload
from hermes_constants import get_hermes_home
before = str(get_hermes_home())
payloads = [process_payload(Path(home)) for home in json.loads(os.environ['DOERS_TEST_HOMES'])]
after = str(get_hermes_home())
print(json.dumps({'before': before, 'after': after, 'payloads': payloads}))
"""
        environment = os.environ | {
            'HERMES_HOME': str(ambient_home),
            'DOERS_TEST_HOMES': json.dumps([str(home) for home in homes]),
            'PYTHONPATH': os.pathsep.join((str(PROJECT), str(RUNTIME), str(RUNTIME_DEPS))),
        }
        result = subprocess.run(
            [str(TEST_PYTHON), '-c', program], cwd=PROJECT, env=environment,
            text=True, capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_external_dirs_precedence_disabled_and_profile_isolation(self):
        steve = self.inventory(self.profile('steve', disabled=True))
        specialist = self.inventory(self.profile('specialist'))

        self.assertEqual(steve['payload']['source'], 'hermes-native')
        self.assertEqual(specialist['payload']['coverage'], 'partial')

        # Native Hermes contract: source identifiers are load names, local wins
        # a duplicate, and disabled entries stay enumerable only in the full view.
        self.assertEqual({row['name'] for row in steve['all']}, {'shared', 'outside-steve'})
        self.assertEqual({row['name'] for row in steve['active']}, {'outside-steve'})
        self.assertEqual({row['name'] for row in specialist['active']}, {'shared', 'outside-specialist'})
        self.assertEqual(next(row for row in steve['all'] if row['name'] == 'shared')['description'], 'steve local winner')

        for observed, expected_names, shared_enabled in (
            (steve, {'shared', 'outside-steve'}, False),
            (specialist, {'shared', 'outside-specialist'}, True),
        ):
            processes = observed['payload']['processes']
            self.assertEqual({row['source_identifier'] for row in processes}, expected_names)
            indexed = {row['source_identifier']: row for row in processes}
            self.assertEqual(indexed['shared']['enabled'], shared_enabled)
            self.assertEqual(indexed['shared']['description'],
                             ('steve' if not shared_enabled else 'specialist') + ' local winner')

        self.assertNotIn('outside-specialist', {row['source_identifier'] for row in steve['payload']['processes']})
        self.assertNotIn('outside-steve', {row['source_identifier'] for row in specialist['payload']['processes']})

    def test_same_runtime_switches_steve_specialist_steve_and_restores_context(self):
        steve_home = self.profile('steve', disabled=True, whatsapp_disabled=True)
        specialist_home = self.profile('specialist')
        ambient_home = self.root / 'ambient-hermes-home'
        ambient_home.mkdir()

        result = self.sequential_payloads(ambient_home, steve_home, specialist_home, steve_home)
        self.assertEqual(Path(result['before']), ambient_home)
        self.assertEqual(Path(result['after']), ambient_home)

        first, specialist, last = result['payloads']
        first_rows = {row['source_identifier']: row for row in first['processes']}
        specialist_rows = {row['source_identifier']: row for row in specialist['processes']}
        last_rows = {row['source_identifier']: row for row in last['processes']}
        self.assertEqual(set(first_rows), {'shared', 'outside-steve'})
        self.assertEqual(set(specialist_rows), {'shared', 'outside-specialist'})
        self.assertEqual(first_rows, last_rows)
        self.assertFalse(first_rows['shared']['enabled'])
        self.assertTrue(specialist_rows['shared']['enabled'])
        self.assertEqual(first_rows['outside-steve']['platform_restrictions'], ['whatsapp'])
        self.assertEqual(specialist_rows['outside-specialist']['platform_restrictions'], [])


if __name__ == '__main__':
    unittest.main()
