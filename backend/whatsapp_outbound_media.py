"""Bounded WhatsApp uploads. The bridge receives bytes and a display name."""
import base64
from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import mimetypes
import os
from pathlib import Path
import stat
import unicodedata
from urllib.parse import quote

MAX_BYTES = 20 * 1024 * 1024
OUTBOX = Path('/tenant/home/document_cache/whatsapp-outbox')
TOOL = 'send_whatsapp_file'
SCHEMA = (
    'Envie um arquivo solicitado para esta mesma conversa. Informe o nome e o conteúdo do arquivo. '
    'Use utf8 para texto (ex.: CSV, TXT, HTML) ou base64 para bytes reais de um arquivo binário. '
    'Preserve o formato solicitado e só confirme o envio com o recibo da ferramenta.',
    {'type': 'object', 'additionalProperties': False, 'required': ['filename', 'encoding', 'content'],
     'properties': {'filename': {'type': 'string', 'minLength': 1, 'maxLength': 180},
                    'encoding': {'type': 'string', 'enum': ['utf8', 'base64']},
                    'content': {'type': 'string', 'minLength': 1, 'maxLength': 18000}}}
)


def display_name(name):
    if (not isinstance(name, str) or not name.strip() or name in ('.', '..') or len(name) > 180
            or '/' in name or '\\' in name or any(unicodedata.category(c).startswith('C') for c in name)):
        raise ValueError('invalid_whatsapp_filename')
    return name


def decode_content(arguments):
    if not isinstance(arguments, dict) or set(arguments) != {'filename', 'encoding', 'content'}:
        raise ValueError('invalid_file')
    name = display_name(arguments['filename'])
    content = arguments['content']
    if not isinstance(content, str) or not 0 < len(content) <= 18000:
        raise ValueError('invalid_file')
    if arguments['encoding'] == 'utf8':
        return name, content.encode('utf8')
    if arguments['encoding'] == 'base64':
        return name, base64.b64decode(content, validate=True)
    raise ValueError('invalid_file')


@dataclass(frozen=True)
class MediaUpload:
    chat: str
    data: bytes
    name: str
    kind: str = 'document'
    caption: str = ''

    def __post_init__(self):
        display_name(self.name)
        if not isinstance(self.data, bytes) or not 0 < len(self.data) <= MAX_BYTES:
            raise ValueError('invalid_whatsapp_file_size')
        if self.kind not in ('image', 'video', 'audio', 'document'):
            raise ValueError('invalid_whatsapp_media_kind')
        if not isinstance(self.caption, str) or len(self.caption.encode()) > 1024:
            raise ValueError('invalid_whatsapp_caption')

    def headers(self, ticket):
        mime = mimetypes.guess_type(self.name, strict=False)[0] or 'application/octet-stream'
        return {'Content-Type': 'application/octet-stream', 'X-Doers-Chat': self.chat, 'X-Doers-Ticket': ticket,
                'X-Doers-Filename': quote(self.name, safe=''), 'X-Doers-Media-Kind': self.kind,
                'X-Doers-Mime': mime, 'X-Doers-Caption': quote(self.caption, safe='')}


def outbox(chat):
    return OUTBOX / hashlib.sha256(chat.encode('ascii')).hexdigest()


def read_outbox(chat, payload):
    """Read a direct child using pinned directory handles, including during races."""
    folder = outbox(chat)
    path = Path(payload['filePath'])
    if path.parent != folder:
        raise ValueError('arquivo fora da pasta de entrega desta conversa')
    display_name(path.name)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    with ExitStack() as stack:
        directory = os.open(folder.anchor, flags)
        stack.callback(os.close, directory)
        for part in folder.parts[1:]:
            directory = os.open(part, flags, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= MAX_BYTES:
                raise ValueError('arquivo inválido ou maior que 20 MiB')
            data = stream.read(MAX_BYTES + 1)
    return MediaUpload(chat, data, payload.get('fileName') or path.name, payload.get('mediaType') or 'document',
                      payload.get('caption') or '')
