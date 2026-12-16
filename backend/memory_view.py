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
            'memory_duplicate': 'Esta informação já está guardada na memória.',
            'memory_unsupported': 'O Hermes instalado ainda não permite esta alteração pelo painel.',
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


SECTIONS = {'memory': 'memory', 'profile': 'user'}


def _native_module():
    from agent import learning_mutations
    return learning_mutations


def _native_store():
    # Hermes builds differ: the store lives in memory_tool_store or memory_tool.
    try:
        from tools.memory_tool_store import MemoryStore
    except ImportError:
        from tools.memory_tool import MemoryStore
    return MemoryStore


def native_memory_capabilities():
    """Probe, never call, the native writers available inside the broker process."""
    result = {'add': False, 'delete': False}
    try:
        module = _native_module()
        result['add'] = callable(getattr(module, 'add_node', None))
        result['delete'] = callable(getattr(module, 'remove_node', None))
    except Exception:
        pass
    if not all(result.values()):
        try:
            store = _native_store()
            result['add'] = result['add'] or callable(getattr(store, 'add', None))
            result['delete'] = result['delete'] or callable(getattr(store, 'remove', None))
        except Exception:
            pass
    return result


def _native_write(home, action, section, text=None, node_id=None, current=None):
    """Add/remove through Hermes' own locked writers; never append to the files directly."""
    from hermes_constants import get_hermes_home
    if Path(get_hermes_home()).absolute() != home or section not in SECTIONS or action not in ('add', 'remove'):
        raise MemoryError('memory_unavailable')
    if action == 'add':
        from tools.memory_tool_store import _scan_memory_content
        if _scan_memory_content(text):
            raise MemoryError('memory_rejected', 400)
    try:
        module = _native_module()
    except ImportError:
        module = None
    if action == 'add' and callable(getattr(module, 'add_node', None)):
        return module.add_node(section, text)
    if action == 'remove' and callable(getattr(module, 'remove_node', None)):
        return module.remove_node(node_id)
    try:
        store = _native_store()()
    except ImportError:
        raise MemoryError('memory_unsupported', 501) from None
    if hasattr(store, 'load_from_disk'):
        store.load_from_disk()
    target = SECTIONS[section]
    raw = store.add(target, text) if action == 'add' else store.remove(target, current)
    if isinstance(raw, str):
        try:
            import json
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    ok = isinstance(raw, dict) and (raw.get('ok') is True or raw.get('success') is True)
    return {'ok': ok, 'message': str(raw.get('message') or raw.get('error') or '') if isinstance(raw, dict) else ''}


def _valid_text(text):
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_ENTRY_CHARS or
            DELIMITER in text or '\x00' in text):
        raise MemoryError('invalid_change', 400)
    text = text.strip()
    if SECRET.search(text):
        raise MemoryError('memory_sensitive', 400)
    return text


class MemoryView:
    def __init__(self, home, native_editor=None, native_writer=None, capabilities=None):
        self.home = Path(home).absolute()
        self.native_editor = native_editor or _native_edit
        self.native_writer = native_writer or _native_write
        # Callers inside the broker pass the probed native capabilities; tests inject them.
        self.native_capabilities = capabilities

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
        native = (self.native_capabilities or {}) if editable else {}
        delete = bool(native.get('delete'))
        return {'source': 'hermes-memory', 'coverage': 'profile-only',
                'observed_at': datetime.now(timezone.utc).isoformat(),
                'entries': [dict(entry, editable=bool(editable), removable=delete) for entry in entries],
                'omitted': omitted, 'capabilities': {'edit': bool(editable), 'add': bool(native.get('add')), 'delete': delete},
                'sections': list(SECTIONS), 'applies_to': 'future_sessions'}

    def _current(self, node_id, revision):
        if not isinstance(node_id, str) or not NODE_ID.fullmatch(node_id) or revision != node_id:
            raise MemoryError('invalid_change', 400)
        entries, _ = self._entries()
        match = NODE_ID.fullmatch(node_id)
        current = next((entry for entry in entries if
                        (parsed := NODE_ID.fullmatch(entry['id'])) and
                        parsed[1] == match[1] and parsed[3] == match[3]), None)
        if current is None:
            raise MemoryError('stale_revision', 409)
        return current

    def _native(self, *args, **kwargs):
        try:
            result = self.native_writer(self.home, *args, **kwargs)
        except MemoryError:
            raise
        except Exception:
            raise MemoryError('memory_unavailable') from None
        if not isinstance(result, dict) or not result.get('ok'):
            message = str(result.get('message', '')).lower() if isinstance(result, dict) else ''
            if 'stale' in message or 'not found' in message or 'no entry' in message:
                raise MemoryError('stale_revision', 409)
            if 'duplicate' in message or 'already' in message:
                raise MemoryError('memory_duplicate', 409)
            raise MemoryError('memory_rejected', 400)

    def add(self, section, text):
        if section not in SECTIONS:
            raise MemoryError('invalid_change', 400)
        if not (self.native_capabilities or {}).get('add'):
            raise MemoryError('memory_unsupported', 501)
        text = _valid_text(text)
        entries, _ = self._entries()
        if any(entry['section'] == section and entry['text'] == text for entry in entries):
            raise MemoryError('memory_duplicate', 409)
        self._native('add', section, text=text)
        result = self.snapshot(editable=True)
        # Readback: the exact text must now exist in the requested section.
        if not any(entry['section'] == section and entry['text'] == text for entry in result['entries']):
            raise MemoryError('memory_rejected', 400)
        return result

    def remove(self, node_id, revision):
        if not (self.native_capabilities or {}).get('delete'):
            raise MemoryError('memory_unsupported', 501)
        current = self._current(node_id, revision)
        same = lambda rows: sum(1 for entry in rows if entry['section'] == current['section'] and entry['text'] == current['text'])
        before = same(self._entries()[0])
        self._native('remove', current['section'], node_id=current['id'], current=current['text'])
        result = self.snapshot(editable=True)
        # Readback: exactly one matching entry disappeared from that section.
        if same(result['entries']) != before - 1:
            raise MemoryError('memory_rejected', 400)
        return result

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
