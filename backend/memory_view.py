"""Bounded profile memory projection and fingerprint-checked native edits.

The caller supplies a server-allowlisted home, never a request path/profile. Native
Hermes imports happen only for an edit and must already be scoped to that home.
"""
import hashlib
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

from backend.hermes import SourceError

MAX_MEMORY_BYTES = 128 * 1024
MAX_ENTRY_CHARS = 16000
MAX_ENTRIES = 300
DELIMITER = '\n§\n'
FILES = (('MEMORY.md', 'memory'), ('USER.md', 'profile'))
NODE_ID = re.compile(r'memory:(memory|profile):([0-9]{1,4}):([a-f0-9]{12})\Z')
SECRET = re.compile(
    r'(?i)(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|'
    r'secret|token|password|senha|authorization|bearer|private[_ -]?key)\s*[:=]\s*\S+|'
    r'\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|'
    r'xox[baprs]-[A-Za-z0-9-]{12,}|eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]+)|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----')


class MemoryError(SourceError):
    def __init__(self, code, status=503):
        self.status = status
        super().__init__(code, {
            'stale_revision': 'Esta memória mudou. Atualize antes de salvar.',
            'invalid_change': 'Confira o texto da memória.',
            'memory_sensitive': 'Esta memória contém informação de acesso e não pode ser editada pelo painel.',
            'memory_rejected': 'O Hermes recusou a alteração. Revise o texto e o limite de memória.',
            'memory_ambiguous': 'A memória contém entradas duplicadas. A edição foi bloqueada para preservar as informações existentes.',
            'memory_format': 'A formatação desta memória requer revisão no Hermes antes da edição pela Doers.',
            'memory_unavailable': 'A memória deste agente está temporariamente indisponível.',
            'not_found': 'Esta memória não está disponível.',
        }.get(code, 'Não foi possível alterar esta memória.'))


def fingerprint(text):
    return hashlib.sha256(text.strip().encode('utf-8')).hexdigest()[:12]


def _read_memory(home, filename):
    """Pin each directory with openat; never follow memory-file symlinks."""
    parent = directory = None
    try:
        parent = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        directory = os.open('memories', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_MEMORY_BYTES:
                raise MemoryError('memory_unavailable')
            raw = stream.read(MAX_MEMORY_BYTES + 1)
            after = os.fstat(stream.fileno())
        if len(raw) > MAX_MEMORY_BYTES or (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            raise MemoryError('memory_unavailable')
        return raw.decode('utf-8-sig')
    except FileNotFoundError:
        if parent is None:
            raise MemoryError('memory_unavailable') from None
        return ''
    except (OSError, UnicodeError):
        raise MemoryError('memory_unavailable') from None
    finally:
        if directory is not None:
            os.close(directory)
        if parent is not None:
            os.close(parent)


def _native_edit(home, node_id, text):
    from hermes_constants import get_hermes_home
    if Path(get_hermes_home()).resolve() != Path(home).resolve():
        raise MemoryError('memory_unavailable')
    from tools.memory_tool_store import _scan_memory_content
    if _scan_memory_content(text):
        raise MemoryError('memory_rejected', 400)
    from tools.memory_tool import load_on_disk_store
    match = NODE_ID.fullmatch(node_id)
    if not match:
        raise MemoryError('invalid_change', 400)
    section, wanted = match[1], match[3]
    filename, target = ('MEMORY.md', 'memory') if section == 'memory' else ('USER.md', 'user')

    def replace_under_native_lock(entries, limit):
        # Hermes normally deduplicates before rewriting the file. Refuse that
        # rewrite if it would silently remove pre-existing duplicate entries.
        raw = _read_memory(home, filename)
        current = [part.strip() for part in raw.split(DELIMITER) if part.strip()]
        if len(current) != len(set(current)):
            raise MemoryError('memory_ambiguous', 409)
        if raw.strip() != DELIMITER.join(current):
            raise MemoryError('memory_format', 409)
        if current != entries:
            raise MemoryError('stale_revision', 409)
        found = [index for index, entry in enumerate(entries) if fingerprint(entry) == wanted]
        if len(found) != 1:
            raise MemoryError('stale_revision', 409)
        replacement = list(entries)
        replacement[found[0]] = text
        if len(replacement) != len(set(replacement)):
            raise MemoryError('memory_ambiguous', 409)
        if len(DELIMITER.join(replacement)) > limit:
            return {'success': False, 'error': 'over_budget'}
        return replacement, 'updated memory'

    result = load_on_disk_store()._mutate(target, replace_under_native_lock)
    return {'ok': bool(isinstance(result, dict) and result.get('success'))}


def native_memory_status(home):
    """Configuration only; actual prompt injection also depends on session mode."""
    from hermes_constants import get_hermes_home
    from hermes_cli.config import get_config_path, load_config_readonly
    from tools.memory_tool import ENTRY_DELIMITER, MemoryStore, get_builtin_memory_store_flags, load_on_disk_store
    from tools.memory_tool_store import _scan_memory_content
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    os.close(fd)
    if (Path(get_hermes_home()).resolve() != Path(home).resolve() or ENTRY_DELIMITER != DELIMITER or
            not callable(getattr(MemoryStore, '_mutate', None)) or not callable(load_on_disk_store) or
            not callable(_scan_memory_content)):
        raise MemoryError('memory_unavailable')
    if Path(get_config_path()).resolve() != (Path(home) / 'config.yaml').resolve():
        raise MemoryError('memory_unavailable')
    try:
        import hermes_yaml as yaml
    except ImportError:
        import yaml
    try:
        from backend.processes import safe_read
        raw = safe_read(home, Path(home) / 'config.yaml', 512 * 1024)
        parsed = yaml.safe_load(raw)
        if parsed is not None and (not isinstance(parsed, dict) or not isinstance(parsed.get('memory', {}), dict)):
            raise MemoryError('memory_unavailable')
    except FileNotFoundError:
        pass  # Hermes defaults are valid when no local config exists.
    except (OSError, ValueError, TypeError, yaml.YAMLError):
        raise MemoryError('memory_unavailable') from None
    config = load_config_readonly()
    if not isinstance(config, dict) or not isinstance(config.get('memory', {}), dict):
        raise MemoryError('memory_unavailable')
    memory, profile = get_builtin_memory_store_flags(config)
    return {'memory': 'enabled' if memory else 'disabled', 'profile': 'enabled' if profile else 'disabled'}


class MemoryView:
    def __init__(self, home, native_editor=None):
        self.home = Path(home).absolute()
        self.native_editor = native_editor or _native_edit

    def _entries(self):
        entries, omitted, index = [], 0, 0
        for filename, section in FILES:
            raw = _read_memory(self.home, filename)
            for text in (chunk.strip() for chunk in raw.split(DELIMITER)):
                if not text:
                    continue
                node_id = f'memory:{section}:{index}:{fingerprint(text)}'
                index += 1
                if index > MAX_ENTRIES:
                    raise MemoryError('memory_unavailable')
                if SECRET.search(text) or len(text) > MAX_ENTRY_CHARS:
                    omitted += 1
                    continue
                entries.append({'id': node_id, 'revision': node_id, 'section': section,
                                'title': text.splitlines()[0].lstrip('# ').strip()[:120], 'text': text})
        return entries, omitted

    def snapshot(self, editable=False, activation=None):
        entries, omitted = self._entries()
        activation = activation or {'memory': 'unknown', 'profile': 'unknown'}
        duplicates, noncanonical = set(), set()
        for filename, section in FILES:
            raw = _read_memory(self.home, filename)
            chunks = [chunk.strip() for chunk in raw.split(DELIMITER) if chunk.strip()]
            if len(chunks) != len(set(chunks)):
                duplicates.add(section)
            elif raw.strip() != DELIMITER.join(chunks):
                noncanonical.add(section)
        try:
            if not editable:
                raise ImportError
            from tools.threat_patterns import scan_for_threats
        except Exception:
            scan_for_threats = None
        projected = []
        for entry in entries:
            flag = activation.get(entry['section'], 'unknown')
            prompt_state = 'disabled' if flag == 'disabled' else 'unknown'
            if flag == 'enabled' and scan_for_threats:
                try:
                    blocked = not entry['text'].startswith('[BLOCKED:') and scan_for_threats(entry['text'], scope='strict')
                    prompt_state = 'sanitized' if blocked else 'eligible'
                except Exception:
                    prompt_state = 'unknown'
            section = entry['section']
            reason = 'duplicate' if section in duplicates else 'format' if section in noncanonical else None
            projected.append(dict(entry, editable=bool(editable and not reason), edit_reason=reason,
                                  prompt_state=prompt_state))
        return {'source': 'hermes-memory', 'coverage': 'profile-only',
                'observed_at': datetime.now(timezone.utc).isoformat(),
                'entries': projected,
                'omitted': omitted, 'capabilities': {'edit': bool(editable), 'add': False, 'delete': False},
                'activation': activation,
                'applies_to': 'future_sessions'}

    def edit(self, node_id, text, revision=None):
        if (not isinstance(node_id, str) or not NODE_ID.fullmatch(node_id) or
                revision != node_id or not isinstance(text, str) or not text.strip() or
                len(text) > MAX_ENTRY_CHARS or DELIMITER in text or '\x00' in text):
            raise MemoryError('invalid_change', 400)
        text = text.strip()
        if SECRET.search(text):
            raise MemoryError('memory_sensitive', 400)
        entries, _ = self._entries()
        # The fingerprint identifies the entry even after preceding cards move.
        match = NODE_ID.fullmatch(node_id)
        current = next((entry for entry in entries if
                        (parsed := NODE_ID.fullmatch(entry['id'])) and
                        parsed[1] == match[1] and parsed[3] == match[3]), None)
        if current is None:
            raise MemoryError('stale_revision', 409)
        # Read both files safely immediately before native code acquires its own
        # cross-process lock. Hermes resolves the fingerprint again under that lock.
        try:
            result = self.native_editor(self.home, node_id, text)
        except MemoryError:
            raise
        except Exception:
            raise MemoryError('memory_unavailable') from None
        if not isinstance(result, dict) or not result.get('ok'):
            stale = isinstance(result, dict) and 'stale' in str(result.get('message', '')).lower()
            raise MemoryError('stale_revision' if stale else 'memory_rejected', 409 if stale else 400)
        return self.snapshot(editable=True)


def memory_payload(home, editable=False):
    return MemoryView(home).snapshot(editable=editable)
