"""Narrow atomic edits to the host gateway's native WhatsApp YAML."""
import json
import os
from pathlib import Path
import stat
import tempfile

from backend.operations import BrokerError
from backend.profile_config_lock import profile_config_lock
from backend.whatsapp_native_policy import load_yaml, read_regular, yaml_module

MAX_CONFIG_BYTES = 1024 * 1024


def edit_whatsapp_config(raw, config, changes, unsupported):
    """Replace specified root WhatsApp settings and preserve the surrounding YAML."""
    try:
        yaml = yaml_module()
    except ImportError:
        unsupported()

    text = raw.decode('utf-8')
    if '\r' in text or not text.endswith('\n'):
        unsupported()
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if not isinstance(root, yaml.MappingNode):
        unsupported()
    sections = [(key, value) for key, value in root.value if key.value == 'whatsapp']
    if len(sections) != 1:
        unsupported()
    section_key, section = sections[0]
    if (not isinstance(section, yaml.MappingNode) or section.flow_style or not section.value or
            section.start_mark.line <= section_key.end_mark.line or section_key.start_mark.column != 0):
        unsupported()
    edits, missing = [], []
    indent = section.value[0][0].start_mark.column
    for name, value in changes.items():
        old = [(key, node) for key, node in section.value if key.value == name]
        encoded = json.dumps(value)
        if not old:
            missing.append(f'{" " * indent}{name}: {encoded}\n')
            continue
        if len(old) != 1:
            unsupported()
        key, node = old[0]
        colon = key.end_mark.index
        start = node.start_mark.index
        end = node.end_mark.index
        if isinstance(node, yaml.SequenceNode) and not node.flow_style and node.value:
            if not all(isinstance(item, yaml.ScalarNode) for item in node.value):
                unsupported()
            end = node.value[-1].end_mark.index
        elif not isinstance(node, (yaml.SequenceNode, yaml.ScalarNode)):
            unsupported()
        if (text[colon:colon + 1] != ':' or start <= colon or end < start or
                text[colon + 1:start].strip() or
                '#' in text[colon + 1:end]):
            unsupported()
        edits.append((colon + 1, end, ' ' + encoded))
    if missing:
        start = section.start_mark.index - indent
        edits.append((start, start, ''.join(missing)))
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    expected = dict(config, whatsapp=dict(config['whatsapp'], **changes))
    result = text.encode('utf-8')
    if len(result) > MAX_CONFIG_BYTES or load_yaml(result) != expected:
        unsupported()
    return result


def write_whatsapp_config(path, raw, candidate, uid, prefix):
    fd, tmp = tempfile.mkstemp(prefix=prefix, dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(candidate)
            os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
            stream.flush()
            os.fsync(stream.fileno())
        with profile_config_lock(path.parent):
            current, _ = read_regular(path, MAX_CONFIG_BYTES, uid)
            if current != raw:
                raise BrokerError('policy_revision_conflict', 409)
            os.replace(tmp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)
