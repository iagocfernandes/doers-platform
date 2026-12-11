"""Point the native Hermes gateway's STT at the image's offline faster-whisper model.

The tenant venv (Python 3.14) has no faster-whisper, so Hermes reports "No STT provider
available" for every WhatsApp voice note. The model and its dependencies live in
/opt/doers-voice for /usr/bin/python3.13; a ``type: command`` STT provider bridges the two.

Run inside the runtime as the tenant user (Hermes re-reads ``stt`` from config.yaml on each
voice note, so no restart is needed; ``echo_transcripts`` only applies after a restart):

    /opt/tenant-venv/bin/python3 -S /opt/platform/deploy/tenants/configure_voice_stt.py --mode stdin
"""
import argparse
import json


PROVIDER = 'doers_voice'
SCRIPT = '/opt/platform/deploy/tenants/whatsapp_voice_stt.py'
ENV = 'PYTHONPATH=/opt/doers-voice/dependencies HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 LC_ALL=C.UTF-8'
COMMANDS = {
    # Any image: short Ogg voice notes only (1 MiB, 60 s), longer ones stay untranscribed.
    'stdin': f'{ENV} /usr/bin/python3.13 {SCRIPT} < {{input_path}} > {{output_path}}',
    # Images with --input support: up to 25 MiB and 15 minutes.
    'file': f'{ENV} /usr/bin/python3.13 {SCRIPT} --input {{input_path}} --output {{output_path}} '
            '--language {language}',
}
TIMEOUT_SECONDS = {'stdin': 60, 'file': 900}


def voice_stt_section(existing, mode, echo_transcripts=None):
    """The merged ``stt`` mapping: other providers and keys in it are kept as they are."""
    if mode not in COMMANDS:
        raise ValueError(f'unknown mode: {mode}')
    section = dict(existing) if isinstance(existing, dict) else {}
    providers = dict(section.get('providers') or {})
    providers[PROVIDER] = {
        'type': 'command',
        'command': COMMANDS[mode],
        'language': 'pt',
        'format': 'txt',
        'timeout': TIMEOUT_SECONDS[mode],
    }
    section.update(enabled=True, provider=PROVIDER, providers=providers)
    if echo_transcripts is not None:
        section['echo_transcripts'] = echo_transcripts
    return section


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--mode', choices=sorted(COMMANDS), required=True)
    parser.add_argument('--echo-transcripts', choices=('true', 'false'),
                        help='gateway echo of each transcript to the chat (read at gateway start)')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)

    import hermes_yaml
    from hermes_cli.config import atomic_config_write, get_config_path

    path = get_config_path()
    config = hermes_yaml.safe_load(path.read_text()) or {}
    if not isinstance(config, dict):
        raise SystemExit(f'{path}: not a mapping')
    echo = None if args.echo_transcripts is None else args.echo_transcripts == 'true'
    section = voice_stt_section(config.get('stt'), args.mode, echo)
    print(json.dumps({'path': str(path), 'stt': section}, indent=2, ensure_ascii=False))
    if args.dry_run or config.get('stt') == section:
        return 0
    atomic_config_write(path, dict(config, stt=section))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
