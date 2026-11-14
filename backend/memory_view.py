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
    if Path(get_hermes_home()).absolute() != home:
        raise MemoryError('memory_unavailable')
    from tools.memory_tool_store import _scan_memory_content
    if _scan_memory_content(text):
        raise MemoryError('memory_rejected', 400)
    from agent.learning_mutations import edit_node
    return edit_node(node_id, text)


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

    def snapshot(self, editable=False):
        entries, omitted = self._entries()
        return {'source': 'hermes-memory', 'coverage': 'profile-only',
                'observed_at': datetime.now(timezone.utc).isoformat(),
                'entries': [dict(entry, editable=bool(editable)) for entry in entries],
                'omitted': omitted, 'capabilities': {'edit': bool(editable), 'add': False, 'delete': False},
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
