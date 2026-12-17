"""Decode a bounded Ogg voice note in memory and transcribe with a local model."""
import io
import sys

import av
from faster_whisper import WhisperModel
import numpy as np


MAX_BYTES = 1024 * 1024
SAMPLE_RATE = 16000
MAX_SAMPLES = 60 * SAMPLE_RATE
MODEL = '/opt/doers-voice/model'


def transcribe(data):
    if len(data) > MAX_BYTES or not data.startswith(b'OggS'):
        return ''
    resampler = av.AudioResampler(format='s16', layout='mono', rate=SAMPLE_RATE)
    samples, length = [], 0
    with av.open(io.BytesIO(data), format='ogg') as container:
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                length += converted.samples
                if length > MAX_SAMPLES:
                    return ''
                samples.append(converted.to_ndarray().flatten())
    if not samples:
        return ''
    audio = np.concatenate(samples).astype(np.float32) / 32768.0
    model = WhisperModel(MODEL, device='cpu', compute_type='int8', cpu_threads=1, local_files_only=True)
    segments, _ = model.transcribe(audio, language='pt', beam_size=1, vad_filter=True, condition_on_previous_text=False)
    return ' '.join(segment.text.strip() for segment in segments if segment.text.strip())[:12000]


if __name__ == '__main__':
    try:
        print(transcribe(sys.stdin.buffer.read(MAX_BYTES + 1)))
    except (av.error.FFmpegError, IndexError, ValueError):
        raise SystemExit(1) from None
