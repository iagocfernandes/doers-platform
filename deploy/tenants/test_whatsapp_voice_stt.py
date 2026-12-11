import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from deploy.tenants import configure_voice_stt as configure
from deploy.tenants import whatsapp_voice_stt as stt


class FakeArray(list):
    def astype(self, _dtype):
        return FakeArray(self)

    def __truediv__(self, scale):
        return FakeArray(value / scale for value in self)


class FakeFrame:
    def __init__(self, count):
        self.samples = count

    def to_ndarray(self):
        return types.SimpleNamespace(flatten=lambda: [16384] * self.samples)


def fake_modules(*, seconds=2.0, transcript='  Responder ao Lucas.  ', calls=None):
    calls = calls if calls is not None else {}

    class FFmpegError(Exception):
        pass

    class Container:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def decode(self, audio):
            remaining = int(seconds * stt.SAMPLE_RATE)
            while remaining > 0:
                step = min(remaining, stt.SAMPLE_RATE)
                remaining -= step
                yield FakeFrame(step)

    def av_open(source, format=None):  # PyAV 19 signature: no metadata_errors
        calls['open'] = (source, format)
        return Container()

    av = types.ModuleType('av')
    av.open = av_open
    av.AudioResampler = lambda **_kwargs: types.SimpleNamespace(resample=lambda frame: [frame])
    av.error = types.SimpleNamespace(FFmpegError=FFmpegError)

    numpy = types.ModuleType('numpy')
    numpy.float32 = 'float32'
    numpy.concatenate = lambda parts: FakeArray(value for part in parts for value in part)

    class WhisperModel:
        def __init__(self, path, **kwargs):
            calls['model'] = (path, kwargs)

        def transcribe(self, audio, **kwargs):
            calls['transcribe'] = (len(audio), kwargs)
            return [types.SimpleNamespace(text=transcript), types.SimpleNamespace(text=' ')], None

    whisper = types.ModuleType('faster_whisper')
    whisper.WhisperModel = WhisperModel
    return {'av': av, 'numpy': numpy, 'faster_whisper': whisper}, calls


class FileModeTests(unittest.TestCase):
    def run_main(self, argv, **fake):
        modules, calls = fake_modules(**fake)
        stderr = io.StringIO()
        with patch.dict(sys.modules, modules), contextlib.redirect_stderr(stderr):
            code = stt.main(argv)
        return code, calls, stderr.getvalue()

    def test_voice_note_is_decoded_without_metadata_errors_and_written_for_hermes(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp, 'aud_0b5505eeaece.ogg'), Path(tmp, 'transcript.txt')
            audio.write_bytes(b'OggS' + b'\0' * 64)
            code, calls, _ = self.run_main(['--input', str(audio), '--output', str(output),
                                            '--language', 'pt-BR'])
            self.assertEqual(code, 0)
            self.assertEqual(output.read_text(encoding='utf-8'), 'Responder ao Lucas.\n')
            self.assertEqual(calls['open'], (str(audio), None))
            self.assertEqual(calls['model'][0], '/opt/doers-voice/model')
            self.assertTrue(calls['model'][1]['local_files_only'])
            self.assertEqual(calls['transcribe'][0], 2 * stt.SAMPLE_RATE)
            self.assertEqual(calls['transcribe'][1]['language'], 'pt')
            self.assertEqual(sorted(os.listdir(tmp)), sorted([audio.name, output.name]))

    def test_notes_over_a_minute_are_accepted_in_file_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp, 'note.ogg'), Path(tmp, 'out.txt')
            audio.write_bytes(b'OggS')
            code, calls, _ = self.run_main(['--input', str(audio), '--output', str(output)], seconds=5 * 60)
            self.assertEqual(code, 0)
            self.assertEqual(calls['transcribe'][0], 5 * 60 * stt.SAMPLE_RATE)

    def test_overlong_or_oversized_audio_fails_with_a_reason_and_no_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp, 'note.ogg'), Path(tmp, 'out.txt')
            audio.write_bytes(b'OggS')
            code, calls, err = self.run_main(['--input', str(audio), '--output', str(output)],
                                             seconds=stt.FILE_MAX_SAMPLES / stt.SAMPLE_RATE + 1)
            self.assertEqual(code, 1)
            self.assertIn('AudioTooLong', err)
            self.assertNotIn('transcribe', calls)
            self.assertFalse(output.exists())

            with patch.object(stt, 'FILE_MAX_BYTES', 3):
                code, calls, err = self.run_main(['--input', str(audio), '--output', str(output)])
            self.assertEqual(code, 1)
            self.assertNotIn('open', calls)
            self.assertFalse(output.exists())

    def test_input_and_output_are_required_together(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            stt.main(['--input', '/tmp/x.ogg'])


class BrokerModeTests(unittest.TestCase):
    def test_short_ogg_contract_is_unchanged(self):
        modules, calls = fake_modules(seconds=3)
        with patch.dict(sys.modules, modules):
            self.assertEqual(stt.transcribe(b'OggS' + b'\0' * 10), 'Responder ao Lucas.')
            self.assertEqual(calls['open'][1], 'ogg')
            self.assertEqual(stt.transcribe(b'RIFF'), '')
            self.assertEqual(stt.transcribe(b'OggS' + b'\0' * stt.MAX_BYTES), '')
        modules, calls = fake_modules(seconds=61)
        with patch.dict(sys.modules, modules):
            self.assertEqual(stt.transcribe(b'OggS'), '')
        self.assertNotIn('transcribe', calls)


@unittest.skipUnless(importlib.util.find_spec('av') and importlib.util.find_spec('numpy'),
                     'PyAV only in the runtime image (/opt/doers-voice/dependencies)')
class RealDecoderTests(unittest.TestCase):
    def test_real_pyav_decodes_an_opus_ogg_to_16k_mono(self):
        import av
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'tone.ogg')
            with av.open(str(path), 'w', format='ogg') as out:
                stream = out.add_stream('libopus', rate=48000)
                stream.layout = 'mono'
                import numpy as np
                frame = av.AudioFrame.from_ndarray(np.zeros((1, 48000), dtype=np.int16), format='s16',
                                                   layout='mono')
                frame.rate = 48000
                for packet in list(stream.encode(frame)) + list(stream.encode(None)):
                    out.mux(packet)
            audio = stt.decode(str(path), max_samples=stt.FILE_MAX_SAMPLES)
            self.assertAlmostEqual(len(audio) / stt.SAMPLE_RATE, 1.0, delta=0.1)


class ConfigureTests(unittest.TestCase):
    def render(self, command, **values):
        for key, value in values.items():
            command = command.replace('{' + key + '}', value)
        return command

    def test_section_selects_the_command_provider_and_keeps_other_settings(self):
        existing = {'echo_transcripts': False, 'local': {'model': 'small'},
                    'providers': {'other': {'type': 'command', 'command': 'x'}}}
        section = configure.voice_stt_section(existing, 'file')
        self.assertEqual(section['provider'], 'doers_voice')
        self.assertTrue(section['enabled'])
        self.assertFalse(section['echo_transcripts'])
        self.assertEqual(section['local'], {'model': 'small'})
        self.assertIn('other', section['providers'])
        self.assertEqual(existing['providers'], {'other': {'type': 'command', 'command': 'x'}})
        provider = section['providers']['doers_voice']
        self.assertEqual((provider['type'], provider['language'], provider['format']), ('command', 'pt', 'txt'))
        self.assertGreaterEqual(provider['timeout'], 900)
        self.assertTrue(configure.voice_stt_section(None, 'stdin', echo_transcripts=True)['echo_transcripts'])
        with self.assertRaises(ValueError):
            configure.voice_stt_section({}, 'cloud')

    def test_commands_override_the_gateway_python_path_and_use_hermes_placeholders(self):
        for mode, command in configure.COMMANDS.items():
            with self.subTest(mode=mode):
                # The gateway exports PYTHONPATH with its Python 3.14 packages; the child must not see it.
                self.assertTrue(command.startswith('PYTHONPATH=/opt/doers-voice/dependencies '))
                self.assertIn('HF_HUB_OFFLINE=1', command)
                self.assertIn('/usr/bin/python3.13 ' + configure.SCRIPT, command)
                self.assertIn('{input_path}', command)
                self.assertIn('{output_path}', command)
                self.assertEqual(configure.SCRIPT, '/opt/platform/deploy/tenants/' + Path(stt.__file__).name)
        rendered = self.render(configure.COMMANDS['file'], input_path="'/a b.ogg'", output_path='/o.txt',
                               language='pt')
        self.assertTrue(rendered.endswith("--input '/a b.ogg' --output /o.txt --language pt"))


if __name__ == '__main__':
    unittest.main()
