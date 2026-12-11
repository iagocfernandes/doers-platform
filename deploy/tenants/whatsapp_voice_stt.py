"""Transcribe a WhatsApp voice note offline with the image's faster-whisper model.

Two entry points share one decoder and one model:

* stdin -> stdout (access broker): a bounded Ogg voice note, at most 1 MiB and 60 s.
* ``--input PATH --output PATH`` (Hermes ``stt.providers.<name>: type: command``): the
  gateway's native voice path, which needs longer notes in any container PyAV reads.

Audio is decoded with PyAV directly. ``faster_whisper.audio.decode_audio`` calls
``av.open(..., metadata_errors="ignore")``, which the bundled PyAV 19 rejects with a
TypeError, so passing a path to ``WhisperModel.transcribe`` would always fail.
"""
import argparse
import io
import os
import sys


SAMPLE_RATE = 16000
MODEL = '/opt/doers-voice/model'

MAX_BYTES = 1024 * 1024
MAX_SAMPLES = 60 * SAMPLE_RATE
MAX_CHARS = 12000

FILE_MAX_BYTES = 25 * 1024 * 1024
FILE_MAX_SAMPLES = 15 * 60 * SAMPLE_RATE
FILE_MAX_CHARS = 48000


class AudioTooLong(ValueError):
    pass


def decode(source, *, max_samples, container_format=None):
    """16 kHz mono float32 PCM, or AudioTooLong once the clip passes ``max_samples``."""
    import av
    import numpy as np

    resampler = av.AudioResampler(format='s16', layout='mono', rate=SAMPLE_RATE)
    samples, length = [], 0
    with av.open(source, format=container_format) as container:
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                length += converted.samples
                if length > max_samples:
                    raise AudioTooLong(f'audio longer than {max_samples // SAMPLE_RATE} seconds')
                samples.append(converted.to_ndarray().flatten())
    if not samples:
        return None
    return np.concatenate(samples).astype(np.float32) / 32768.0


def recognize(audio, language, max_chars):
    from faster_whisper import WhisperModel

    model = WhisperModel(MODEL, device='cpu', compute_type='int8', cpu_threads=1, local_files_only=True)
    segments, _ = model.transcribe(audio, language=language, beam_size=1, vad_filter=True,
                                   condition_on_previous_text=False)
    return ' '.join(segment.text.strip() for segment in segments if segment.text.strip())[:max_chars]


def transcribe(data):
    """Broker contract: '' for anything that is not a short Ogg voice note."""
    if len(data) > MAX_BYTES or not data.startswith(b'OggS'):
        return ''
    try:
        audio = decode(io.BytesIO(data), max_samples=MAX_SAMPLES, container_format='ogg')
    except AudioTooLong:
        return ''
    if audio is None:
        return ''
    return recognize(audio, 'pt', MAX_CHARS)


def transcribe_file(path, language='pt'):
    """Hermes command-provider contract: transcript text, or ValueError with the reason."""
    size = os.stat(path).st_size
    if not 0 < size <= FILE_MAX_BYTES:
        raise ValueError(f'audio file must be 1 byte to {FILE_MAX_BYTES // (1024 * 1024)} MiB')
    audio = decode(path, max_samples=FILE_MAX_SAMPLES)
    if audio is None:
        return ''
    return recognize(audio, (language or 'pt').split('-')[0].lower() or 'pt', FILE_MAX_CHARS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--input')
    parser.add_argument('--output')
    parser.add_argument('--language', default='pt')
    args = parser.parse_args(argv)
    if bool(args.input) != bool(args.output):
        parser.error('--input and --output go together')

    import av

    if not args.input:
        try:
            print(transcribe(sys.stdin.buffer.read(MAX_BYTES + 1)))
        except (av.error.FFmpegError, IndexError, ValueError):
            return 1
        return 0
    try:
        text = transcribe_file(args.input, args.language)
    except (av.error.FFmpegError, IndexError, OSError, ValueError) as exc:
        print(f'whatsapp_voice_stt: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    tmp = args.output + '.partial'
    with open(tmp, 'w', encoding='utf-8') as file:
        file.write(text + '\n' if text else '')
    os.replace(tmp, args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
