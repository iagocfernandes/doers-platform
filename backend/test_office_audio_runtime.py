import os
import contextlib
import io
import json
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from backend.office_audio_runtime import approved_tts_provider, main, private_audio_path


class OfficeAudioPathTests(unittest.TestCase):
    def test_provider_change_requires_fixed_operator_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'operator.json'
            with patch('backend.office_audio_runtime.OPERATOR_CONFIG', str(config)):
                self.assertIsNone(approved_tts_provider(None))
                config.write_text('{"audio_tts_provider": null}')
                with self.assertRaises(ValueError):
                    approved_tts_provider('edge')
                config.write_text('{"audio_tts_provider": "edge"}')
                self.assertEqual(approved_tts_provider('edge'), 'edge')
                with self.assertRaises(ValueError):
                    approved_tts_provider('openai')

    def test_office_edge_override_is_explicit_and_default_remains_unset(self):
        seen = []
        def provider(**kwargs):
            seen.append(kwargs.get('provider'))
            return {'success': True}
        with patch('backend.office_audio_runtime.native_audio', provider), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['speak', '--text', 'Teste', '--output', '/unused.mp3']), 0)
            self.assertEqual(main(['speak', '--provider', 'edge', '--text', 'Teste', '--output', '/unused.mp3']), 0)
        self.assertEqual(seen, [None, 'edge'])

    def test_direct_cli_does_not_shadow_standard_library_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            inbox = root / 'media' / str(uuid4()) / 'inbox'
            inbox.mkdir(parents=True)
            audio = inbox / 'test.wav'
            audio.write_bytes(b'RIFF')
            home, source = root / 'home', root / 'native'
            home.mkdir()
            for package in ('tools', 'hermes_cli'):
                (source / package).mkdir(parents=True)
                (source / package / '__init__.py').write_text('')
            (source / 'tools' / 'transcription_tools.py').write_text('')
            (source / 'hermes_cli' / 'web_server_profiles.py').write_text(
                'from contextlib import nullcontext\ndef _config_profile_scope(profile): return nullcontext()\n')
            (source / 'tools' / 'voice_mode.py').write_text(
                'import platform\ndef transcribe_recording(path): return {"success": True, "transcript": platform.system()}\n')
            helper = Path(__file__).with_name('office_audio_runtime.py')
            result = subprocess.run([sys.executable, str(helper), '--media-root', str(root / 'media'),
                                     '--hermes-home', str(home), '--hermes-source', str(source),
                                     'transcribe', str(audio)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(json.loads(result.stdout)['success'])

    def test_provider_diagnostics_never_enter_terminal_result(self):
        def provider(**kwargs):
            print('private provider diagnostic')
            print('private provider diagnostic', file=sys.stderr)
            return {'success': False, 'error': 'private provider diagnostic'}
        output, errors = io.StringIO(), io.StringIO()
        with patch('backend.office_audio_runtime.native_audio', provider), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = main(['transcribe', '/untrusted.wav'])
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(output.getvalue()), {'success': False, 'error': 'native_audio_failed'})
        self.assertEqual(errors.getvalue(), '')

    def test_only_exact_run_direction_and_regular_files_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            run = root / str(uuid4())
            inbox, outbox = run / 'inbox', run / 'outbox'
            inbox.mkdir(parents=True)
            outbox.mkdir()
            source = inbox / 'recording.wav'
            source.write_bytes(b'RIFF')
            self.assertEqual(source, private_audio_path(source, root, 'inbox', must_exist=True))
            self.assertEqual(outbox / 'answer.mp3', private_audio_path(outbox / 'answer.mp3', root, 'outbox', must_exist=False))
            for path, direction in ((source, 'outbox'), (root / 'other.wav', 'inbox'), (inbox / '..' / 'outbox' / 'x.mp3', 'outbox')):
                with self.assertRaises(ValueError):
                    private_audio_path(path, root, direction, must_exist=True)

    def test_symlinks_hardlinks_and_existing_output_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            run = root / str(uuid4())
            inbox, outbox = run / 'inbox', run / 'outbox'
            inbox.mkdir(parents=True)
            outbox.mkdir()
            source = inbox / 'original.wav'
            source.write_bytes(b'RIFF')
            linked = inbox / 'linked.wav'
            linked.symlink_to(source)
            with self.assertRaises(ValueError):
                private_audio_path(linked, root, 'inbox', must_exist=True)
            linked.unlink()
            os.link(source, linked)
            with self.assertRaises(ValueError):
                private_audio_path(source, root, 'inbox', must_exist=True)
            target = outbox / 'answer.mp3'
            target.write_bytes(b'audio')
            with self.assertRaises(ValueError):
                private_audio_path(target, root, 'outbox', must_exist=False)


if __name__ == '__main__':
    unittest.main()
