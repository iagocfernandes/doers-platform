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

def clean(value):
    value = value if isinstance(value, str) else ''
    # Suppress whole credential-looking lines; never interpolate environment placeholders.
    return '\n'.join('[Informação de acesso ocultada]' if SECRET_LINE.search(line) or
                     re.search(r'\b(?:sk-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{20,}\.)', line)
                     else line for line in value.splitlines())

def safe_read(root, path, maximum=MAX_SKILL):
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
        return raw.decode('utf-8')
    finally:
        os.close(directory)

def _local_process_payload(home):
    home = Path(home)
    root = home / 'skills'
    # No defaults/inheritance guessing. Only report activation when a fresh ordinary
    # profile config was successfully read; unsupported config backends stay unknown.
    disabled, platform_disabled, known = set(), {}, False
    try:
        cfg = yaml.safe_load(safe_read(home, home / 'config.yaml', 512 * 1024)) or {}
        skills = cfg.get('skills', {})
        if isinstance(skills, dict):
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
                for line in clean(body).splitlines():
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
                processes.append({'id': hashlib.sha256(identifier.encode()).hexdigest()[:24],
                                  'source_identifier': identifier,
                                  'name': name, 'description': clean(metadata.get('description'))[:1500],
                                  'category': clean(metadata.get('category') or (rel.parts[0] if len(rel.parts) > 1 else 'Geral'))[:100],
                                  'enabled': enabled, 'activation_scope': 'local-profile-config', 'availability': 'disabled' if enabled is False else ('installed' if enabled is True else 'unknown'),
                                  'platform_restrictions': restrictions, 'sections': sections,
                                  'capabilities': {'toggle': False, 'edit': False},
                                  'control_reason': 'A alteração de processos requer uma configuração do Hermes com controle seguro de concorrência.'})
            except (OSError, ValueError, TypeError, UnicodeError, yaml.YAMLError):
                omitted += 1
    return {'source': 'hermes-server', 'observed_at': datetime.now(timezone.utc).isoformat(),
            'coverage': 'partial', 'coverage_label': 'Leitura parcial da pasta de skills deste perfil; outras fontes reconhecidas pelo Hermes não estão incluídas.' if root.is_dir() and not root.is_symlink() else 'Pasta local de skills indisponível; o inventário do Hermes não foi confirmado.',
            'processes': processes, 'omitted': omitted, 'capabilities': {'toggle': False, 'edit': False}}


def process_payload(home):
    """Use the installed Hermes resolver in this profile; retain an honest fallback.

    Hermes keeps its home override in a ContextVar. Never mutate process environment
    or cwd: the control broker can serve several independent bindings and profiles.
    """
    try:
        from hermes_constants import set_hermes_home_override, reset_hermes_home_override
        from agent.skill_utils import get_disabled_skill_names, is_disabled_entry
        from tools.skills_tool import _skill_catalog
    except Exception:
        return _local_process_payload(home)
    token = set_hermes_home_override(Path(home))
    try:
        # Refuse to infer activation from a malformed ordinary config, which
        # Hermes' discovery helper otherwise treats as an empty configuration.
        try:
            config = yaml.safe_load(safe_read(home, Path(home) / 'config.yaml', 512 * 1024))
            if config is not None and (not isinstance(config, dict) or not isinstance(config.get('skills', {}), dict)):
                return _local_process_payload(home)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, yaml.YAMLError):
            return _local_process_payload(home)
        # The resolver applies source precedence, ambiguity, and visibility gates.
        # Its config-UI mode retains globally disabled skills for this inventory.
        catalog = _skill_catalog(skip_disabled=True)
        disabled = get_disabled_skill_names()
        channels = ('whatsapp', 'telegram', 'slack', 'discord', 'email', 'cli')
        channel_disabled = {channel: get_disabled_skill_names(channel) for channel in channels}
        processes, omitted, details_omitted, total_bytes = [], 0, 0, 0
        for entry in catalog:
            identifier = entry.get('load_name')
            if not isinstance(identifier, str) or not identifier:
                continue
            enabled = not is_disabled_entry(entry, disabled)
            restrictions = [channel for channel in channels if is_disabled_entry(entry, channel_disabled[channel])]
            sections = []
            try:
                raw = safe_read(entry['root'], entry['path'])
                if raw.startswith('---\n') and raw.count('---') >= 2:
                    metadata = yaml.safe_load(raw.split('---', 2)[1])
                    if metadata is not None and not isinstance(metadata, dict):
                        raise ValueError('Invalid frontmatter')
            except (OSError, ValueError, TypeError, UnicodeError, KeyError, yaml.YAMLError):
                omitted += 1
                continue
            try:
                if total_bytes + len(raw.encode()) > 1024 * 1024:
                    raise ValueError('Detail budget exceeded')
                total_bytes += len(raw.encode())
                body = raw.split('---', 2)[2].lstrip('\r\n') if raw.startswith('---\n') and raw.count('---') >= 2 else raw
                title, lines = 'Visão geral', []
                for line in clean(body).splitlines():
                    heading = re.match(r'^#{1,6}\s+(.+)$', line)
                    if heading:
                        if lines:
                            sections.append({'title': title, 'body': '\n'.join(lines).strip()})
                        title, lines = heading[1][:180], []
                    else:
                        lines.append(line)
                if lines:
                    sections.append({'title': title, 'body': '\n'.join(lines).strip()})
            except (OSError, ValueError, TypeError, UnicodeError, KeyError):
                details_omitted += 1
            processes.append({'id': hashlib.sha256(identifier.encode()).hexdigest()[:24],
                              'source_identifier': identifier,
                              'source_type': {0: 'project', 1: 'profile', 2: 'create_dir', 3: 'external'}.get(entry.get('tier'), 'unknown'),
                              'name': clean(entry.get('name'))[:160],
                              'description': clean(entry.get('description'))[:1500],
                              'category': clean(entry.get('category') or 'Geral')[:100],
                              'enabled': enabled, 'activation_scope': 'hermes-current-context',
                              'availability': 'installed' if enabled else 'disabled',
                              'platform_restrictions': restrictions, 'sections': sections,
                              'capabilities': {'toggle': False, 'edit': False},
                              'control_reason': 'A alteração de skills ainda não está disponível.'})
        return {'source': 'hermes-native', 'observed_at': datetime.now(timezone.utc).isoformat(),
                'coverage': 'partial',
                'coverage_label': 'Fontes de skills resolvidas pelo Hermes neste contexto; plugins e outros contextos de projeto ou canal não foram confirmados.',
                'processes': processes, 'omitted': omitted, 'details_omitted': details_omitted, 'capabilities': {'toggle': False, 'edit': False}}
    except Exception:
        # Missing/incompatible runtime or an unreadable native configuration must
        # never turn a partial directory scan into a complete native inventory.
        return _local_process_payload(home)
    finally:
        reset_hermes_home_override(token)
