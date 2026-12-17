"""Invoke the installed offline transcriber without the broker's credentials."""
import subprocess


def transcribe(audio):
    try:
        result = subprocess.run(
            ['/usr/bin/python3', '/opt/platform/deploy/tenants/whatsapp_voice_stt.py'],
            input=audio, capture_output=True, timeout=35,
            env={
                'PATH': '/usr/bin:/bin',
                'LC_ALL': 'C.UTF-8',
                'PYTHONPATH': '/opt/doers-voice/dependencies',
                'PYTHONDONTWRITEBYTECODE': '1',
                'HF_HUB_OFFLINE': '1',
            },
        )
        if result.returncode == 0 and len(result.stdout) <= 48000:
            return result.stdout.decode('utf-8').strip()
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return ''
