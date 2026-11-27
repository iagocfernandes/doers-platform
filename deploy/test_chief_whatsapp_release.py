import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location('chief_whatsapp_release', HERE / 'chief_whatsapp_release.py')
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


RUN_TURN = b'''async def turn(self, event, prepared, source, session_entry, session_key, run_generation, history, message_text):
    if True:
        if True:
            _run_start_session_id = session_entry.session_id
            _turn_source = source
            _turn_channel_prompt = ''
            agent_result = await self._run_agent(
                message=message_text, context_prompt=prepared.context_prompt, history=history, source=_turn_source,
                session_id=_run_start_session_id, session_key=session_key,
                run_generation=run_generation, event_message_id=self._reply_anchor_for_event(event),
                inbound_message_id=str(event.message_id) if event.message_id else None,
                channel_prompt=_turn_channel_prompt, moa_config=getattr(event, "_moa_config", None),
                title_user_message=prepared.title_user_message,
                persist_user_message=prepared.persist_user_message,
                persist_user_timestamp=prepared.persist_user_timestamp,
                persist_user_display_kind=prepared.persist_user_display_kind,
                reply_expected=event.reply_expected,
                persist_user_display_metadata={},
                message_type=event.message_type,
                scheduled_heartbeat=bool(getattr(event, "_heartbeat_session_id", None)),
            )
            return agent_result
'''

RUNNER = b'''class Runner:
    def projection(self, ctx, api=None, room=None, platform_key='whatsapp'):
        if api is not None and room is None:
            from backend.office_connected_tools import add_connected_toolsets
            ctx.enabled_toolsets = add_connected_toolsets(ctx.enabled_toolsets, ctx.session_id)
        if api is not None:
            pass
        return ctx.enabled_toolsets
'''

MODULE = b'''from contextlib import contextmanager
@contextmanager
def admitted(event, source, session):
    yield
def add_toolsets(toolsets, session, inbound_message):
    return toolsets
def filter_tool_names(tools, enabled_toolsets):
    return tools
def explicit_panel_toolsets(enabled_toolsets):
    return False
'''

MODEL_TOOLS = b'''def _apply_toolset_selection(*args, **kwargs):
    pass
def check_fn_cache_scope():
    return None
def select(enabled_toolsets, disabled_toolsets, quiet_mode):
    tools = set()
    if disabled_toolsets:
        _apply_toolset_selection(tools, disabled_toolsets, quiet_mode, disable=True)
    return tools
def cache(enabled_toolsets):
    profile_scope = check_fn_cache_scope()
    return profile_scope
'''

RELAY = f'''GATEWAY_GID = 987
SETTINGS_UID = 10002
PRIVATE_SOCKET_MODE = 0o660
SETTINGS_SOCKET = "{release.SETTINGS_SOCKET}"
BINDING = "{release.BINDING}"
def main():
    return 0
'''.encode()

UNIT = f'''[Service]
User=doers-chief-wa-relay
Group=steve-staging
SupplementaryGroups=doers-chief-wa-relay
RuntimeDirectory=doers-chief-whatsapp
RuntimeDirectoryMode=0750
UMask=0007
Environment=DOERS_CHIEF_SETTINGS_SOCKET={release.SETTINGS_SOCKET}
Environment=DOERS_CHIEF_BINDING={release.BINDING}
ExecStart={release.UNIT_RELEASE_TOKEN}/relay/relay_main.py
'''.encode()

CATALOG = b'''{
  "googlecalendar_list_events": {
    "description": "List events visible to the bound actor",
    "parameters": {"type": "object"}
  }
}
'''
CATALOG_SOURCE_SHA = 'c' * 40

GATEWAY_UNIT = b'''[Service]
User=steve-staging
Group=steve-staging
Environment=PYTHONPATH=/srv/doers/platform/app
TimeoutStopSec=1860
ExecStart=/srv/doers/steve-runtime/bin/steve gateway run --external-supervisor
'''


class ChiefWhatsAppReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.capture = self.root / 'capture'
        self.sources = self.root / 'sources'
        self.capture.mkdir()
        self.sources.mkdir()
        (self.capture / 'run_turn.py').write_bytes(RUN_TURN)
        (self.capture / 'run_turn_runner.py').write_bytes(RUNNER)
        (self.capture / 'model_tools.py').write_bytes(MODEL_TOOLS)
        (self.capture / 'steve-gateway.service').write_bytes(GATEWAY_UNIT)
        (self.sources / 'doers_chief_whatsapp.py').write_bytes(MODULE)
        (self.sources / 'relay_main.py').write_bytes(RELAY)
        (self.sources / release.RELAY_UNIT).write_bytes(UNIT)
        (self.sources / 'read_catalog.json').write_bytes(CATALOG)
        self.pins = {'run_turn.py': hashlib.sha256(RUN_TURN).hexdigest(),
                     'run_turn_runner.py': hashlib.sha256(RUNNER).hexdigest(),
                     'model_tools.py': hashlib.sha256(MODEL_TOOLS).hexdigest()}

    def tearDown(self):
        self.temporary.cleanup()

    def build(self):
        artifact = self.root / 'artifact'
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True):
            manifest = release.build(
                self.capture / 'run_turn.py', self.capture / 'run_turn_runner.py',
                self.capture / 'model_tools.py', self.sources,
                self.sources / 'read_catalog.json', CATALOG_SOURCE_SHA, artifact)
        return artifact, manifest

    def checked(self, artifact):
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True):
            return release.check(artifact)

    def test_builds_versioned_overlay_with_catalog_and_exact_gateway_contract(self):
        artifact, manifest = self.build()
        checked = self.checked(artifact)
        self.assertEqual(checked['version'], manifest['version'])
        self.assertRegex(manifest['version'], r'^[a-f0-9]{16}$')
        turn = (artifact / 'payload/gateway/run_turn.py').read_text()
        self.assertIn('with doers_chief_whatsapp.admitted(event, _turn_source, _run_start_session_id):', turn)
        runner = (artifact / 'payload/gateway/run_turn_runner.py').read_text()
        self.assertIn("elif room is None and platform_key == 'whatsapp':", runner)
        self.assertIn('ctx.enabled_toolsets, ctx.session_id, ctx.inbound_message_id)', runner)
        self.assertNotIn('await asyncio.to_thread', runner)
        model_tools = (artifact / 'payload/hermes/model_tools.py').read_text()
        self.assertIn('return filter_tool_names(tools, enabled_toolsets)', model_tools)
        self.assertIn('if explicit_panel_toolsets(enabled_toolsets):', model_tools)
        drop_in = (artifact / 'payload/systemd/90-doers-chief-whatsapp.conf').read_text()
        self.assertIn(':/srv/doers/platform/app', drop_in)
        self.assertIn('DOERS_CHIEF_WHATSAPP_SOCKET=/run/doers-chief-whatsapp/relay.sock', drop_in)
        self.assertEqual(drop_in.count('BindReadOnlyPaths='), 3)
        self.assertEqual(manifest['deployment']['payload/systemd/' + release.RELAY_UNIT],
                         '/etc/systemd/system/' + release.RELAY_UNIT)
        self.assertEqual(manifest['settings_socket'], release.SETTINGS_SOCKET)
        self.assertEqual(manifest['settings_container_socket'], '/run/guided/whatsapp-relay.sock')
        self.assertEqual(manifest['catalog_source_sha'], CATALOG_SOURCE_SHA)
        self.assertEqual(manifest['binding'], release.BINDING)
        self.assertEqual((artifact / 'payload/python/read_catalog.json').read_bytes(), release.catalog(CATALOG))

    def test_source_pin_catalog_and_artifact_drift_fail_closed(self):
        with self.assertRaisesRegex(ValueError, 'source_pin_mismatch'):
            release.build(self.capture / 'run_turn.py', self.capture / 'run_turn_runner.py',
                          self.capture / 'model_tools.py', self.sources,
                          self.sources / 'read_catalog.json', CATALOG_SOURCE_SHA, self.root / 'rejected')
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True):
            (self.sources / 'read_catalog.json').write_text('{"write": {}}')
            with self.assertRaisesRegex(ValueError, 'read_catalog_invalid'):
                release.build(self.capture / 'run_turn.py', self.capture / 'run_turn_runner.py',
                              self.capture / 'model_tools.py', self.sources,
                              self.sources / 'read_catalog.json', CATALOG_SOURCE_SHA,
                              self.root / 'invalid-catalog')
        (self.sources / 'read_catalog.json').write_bytes(CATALOG)
        artifact, _ = self.build()
        target = artifact / 'payload/gateway/run_turn.py'
        target.write_text(target.read_text() + '# drift\n')
        with self.assertRaisesRegex(ValueError, 'artifact_digest_mismatch'):
            self.checked(artifact)

    def test_stage_checks_read_only_capture_and_rollback_is_sandboxed(self):
        artifact, manifest = self.build()
        stage_root = self.root / 'stage'
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True):
            marker = release.stage(artifact, stage_root, self.capture / 'steve-gateway.service')
            self.assertEqual(marker['version'], manifest['version'])
            for destination in manifest['deployment'].values():
                self.assertTrue(release.staged_path(stage_root, destination).is_file())
            receipt = release.rollback(artifact, stage_root)
        self.assertEqual(receipt['version'], manifest['version'])
        self.assertTrue((stage_root / release.ROLLBACK_RECEIPT).is_file())
        self.assertFalse((stage_root / release.STAGE_MARKER).exists())
        for destination in manifest['deployment'].values():
            self.assertFalse(release.staged_path(stage_root, destination).exists())

    def test_production_roots_bad_gateway_and_partial_rollback_are_rejected(self):
        for path in ('/etc', '/usr/local/test', '/srv/stage', '/run/stage'):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'production_stage_root_forbidden'):
                release.sandbox(Path(path))
        artifact, manifest = self.build()
        bad_unit = self.capture / 'bad.service'
        bad_unit.write_bytes(GATEWAY_UNIT.replace(b'TimeoutStopSec=1860', b'TimeoutStopSec=10'))
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True), self.assertRaisesRegex(
                ValueError, 'gateway_unit_capture_changed'):
            release.stage(artifact, self.root / 'bad-stage', bad_unit)
        stage_root = self.root / 'stage'
        with patch.dict(release.SOURCE_PINS, self.pins, clear=True):
            release.stage(artifact, stage_root, self.capture / 'steve-gateway.service')
            destination = next(iter(manifest['deployment'].values()))
            release.staged_path(stage_root, destination).write_text('changed')
            with self.assertRaisesRegex(ValueError, 'staged_file_changed'):
                release.rollback(artifact, stage_root)
        self.assertTrue(all(release.staged_path(stage_root, path).exists()
                            for path in manifest['deployment'].values()))


if __name__ == '__main__':
    unittest.main()
