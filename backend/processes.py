"""Read only installed skill documents; never execute a skill or follow its links."""
import hashlib
import os
import re
try:
    import hermes_yaml as yaml
except ImportError:
    import yaml
from datetime import datetime, timezone
from pathlib import Path

MAX_SKILL = 96 * 1024
from backend.memory_view import SECRET as SECRET_LINE

HIDDEN = '[Informação de acesso ocultada]'
# Forms that show up inside documents: JSON fields, AWS keys and passwords inside an address.
SECRET_FORMS = re.compile(r'''(?i)["'](?:[a-z_-]{0,40}(?:(?:api|access|private|secret)[_-]?key|token|secret|password|senha))["']\s*[:=]\s*["'][^"']+|'''
                          r'''secret[_a-z]{0,40}key\s*[:=]\s*\S+|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|://[^/\s:@]*:[^/\s@]+@''')
# Without its end, only the lines that look like key content go; a document may just mention the header.
KEY_BLOCK = re.compile(r'-----BEGIN [A-Z ]{0,20}PRIVATE KEY-----(?:[\s\S]{0,16000}?-----END [A-Z ]{0,20}PRIVATE KEY-----|'
                       r'(?:\s+[A-Za-z0-9+/=]{16,}(?=\s|\Z))*)')

def clean(value):
    value = value if isinstance(value, str) else ''
    # Suppress whole credential-looking lines; never interpolate environment placeholders.
    return '\n'.join(HIDDEN if SECRET_LINE.search(line) or
                     re.search(r'\b(?:sk-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{20,}\.)', line)
                     else line for line in value.splitlines())

def clean_document(value):
    """Same filter plus the forms found in stored files. Chat keeps `clean`: a JSON draft there is not a leak."""
    value = KEY_BLOCK.sub(HIDDEN, value if isinstance(value, str) else '')
    return '\n'.join(HIDDEN if SECRET_FORMS.search(line) else line for line in clean(value).splitlines())

def safe_read(root, path, maximum=MAX_SKILL):
    return safe_bytes(root, path, maximum).decode('utf-8')

def safe_bytes(root, path, maximum=MAX_SKILL):
    root, path = Path(root).absolute(), Path(path).absolute()
    if not path.is_relative_to(root):
        raise ValueError('Outside root')
    # openat/O_NOFOLLOW each component prevents symlink escapes including directory races.
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = path.relative_to(root).parts
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            import stat
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError('Not regular')
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError('Too large')
        return raw
    finally:
        os.close(directory)

def process_payload(home, controllable=False, index=None, *, scope=None):
    home = Path(home)
    root = home / 'skills'
    # No defaults/inheritance guessing. Only report activation when a fresh ordinary
    # profile config was successfully read; unsupported config backends stay unknown.
    disabled, platform_disabled, known, revision = set(), {}, False, None
    try:
        cfg = yaml.safe_load(safe_read(home, home / 'config.yaml', 512 * 1024)) or {}
        skills = cfg.get('skills', {})
        if skills is None:
            skills = {}
        if isinstance(skills, dict):
            from backend.agent_admin import skills_revision
            revision = skills_revision(skills, scope)
            values = skills.get('disabled') or []
            disabled = set([values] if isinstance(values, str) else values)
            platform_disabled = skills.get('platform_disabled') or {}
            known = True
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError):
        pass
    processes, omitted, total_bytes = [], 0, 0
    if root.is_dir() and not root.is_symlink():
        for directory, subdirs, files in os.walk(root, followlinks=False):
            rel = Path(directory).relative_to(root)
            subdirs[:] = sorted(d for d in subdirs if not d.startswith('.') and not (Path(directory) / d).is_symlink()) if len(rel.parts) < 5 else []
            if 'SKILL.md' not in files:
                continue
            if len(processes) >= 250:
                omitted += 1
                continue
            path = Path(directory) / 'SKILL.md'
            try:
                raw = safe_read(root, path)
                if total_bytes + len(raw.encode()) > 1024 * 1024:
                    omitted += 1
                    continue
                total_bytes += len(raw.encode())
                metadata, body = {}, raw
                if raw.startswith('---\n'):
                    split = raw.split('---', 2)
                    if len(split) == 3:
                        metadata = yaml.safe_load(split[1]) or {}
                        body = split[2].lstrip('\r\n')
                if not isinstance(metadata, dict):
                    metadata = {}
                identifier = path.parent.relative_to(root).as_posix()
                name = clean(metadata.get('name') or path.parent.name)[:160]
                sections, title, lines = [], 'Visão geral', []
                for line in clean_document(body).splitlines():
                    heading = re.match(r'^#{1,6}\s+(.+)$', line)
                    if heading:
                        if lines:
                            sections.append({'title': title, 'body': '\n'.join(lines).strip()})
                        title, lines = heading[1][:180], []
                    else:
                        lines.append(line)
                if lines:
                    sections.append({'title': title, 'body': '\n'.join(lines).strip()})
                enabled = (name not in disabled and identifier not in disabled) if known else None
                if name == 'hermes-agent':
                    enabled = True
                restrictions = sorted(k for k, v in platform_disabled.items() if isinstance(v, (list, str)) and
                                      (name in ([v] if isinstance(v, str) else v) or identifier in ([v] if isinstance(v, str) else v))) if isinstance(platform_disabled, dict) else []
                process_id = hashlib.sha256(identifier.encode()).hexdigest()[:24]
                from backend.agent_admin import PROTECTED_PROCESSES
                protected = name in PROTECTED_PROCESSES or identifier in PROTECTED_PROCESSES
                toggle = bool(controllable and known and not protected)
                if index is not None:
                    index[process_id] = (name, identifier)
                processes.append({'id': process_id, 'revision': revision, 'protected': protected,
                                  'name': name, 'description': clean(metadata.get('description'))[:1500],
                                  'category': clean(metadata.get('category') or (rel.parts[0] if len(rel.parts) > 1 else 'Geral'))[:100],
                                  'enabled': enabled, 'activation_scope': 'local-profile-config', 'availability': 'disabled' if enabled is False else 'installed',
                                  'platform_restrictions': restrictions, 'sections': sections,
                                  'capabilities': {'toggle': toggle, 'edit': False},
                                  'control_reason': None if toggle else
                                  'Este processo é essencial para o agente e permanece ativo.' if protected else
                                  'A configuração de processos deste perfil não pôde ser lida com segurança.' if controllable else
                                  'A alteração de processos requer uma configuração do Hermes com controle seguro de concorrência.'})
            except (OSError, ValueError, TypeError, UnicodeError, yaml.YAMLError):
                omitted += 1
    return {'source': 'hermes-server', 'observed_at': datetime.now(timezone.utc).isoformat(),
            'coverage': 'profile-skills', 'coverage_label': 'Processos instalados neste perfil; fontes externas não incluídas.',
            'processes': processes, 'omitted': omitted, 'revision': revision, 'applies_to': 'future_sessions',
            'capabilities': {'toggle': bool(controllable and known), 'edit': False}}
