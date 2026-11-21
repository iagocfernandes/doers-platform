"""Materialize a structural manifest through the disposable Office fixture."""
from collections import Counter
from ctypes import CDLL, c_char_p, c_int, c_uint, get_errno
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend.office_workspace_databases import WORKSPACE_PROPERTY_TYPES, WORKSPACE_VIEW_LAYOUTS
from backend.office_workspace_pages import MAX_PARENT_DEPTH
from backend.operations import BrokerError


MAX_MANIFEST_BYTES = 2 * 1024 * 1024
STATE_MARKER = '.doers-workspace-preview.json'
STATE_DATABASE = 'office-actions.sqlite'
BUILTIN_FIELDS = {'title': 'title', 'created_at': 'created_at', 'updated_at': 'updated_at'}
FIELD_ALIASES = {'rich_text': 'text', 'status': 'select', 'created_time': 'created_at',
                 'last_edited_time': 'updated_at', 'multi-select': 'multi_select'}
LAYOUT_ALIASES = {'grid': 'table', 'kanban': 'board'}
LAYOUT_NAMES = {'table': 'Tabela', 'list': 'Lista', 'board': 'Quadro', 'calendar': 'Calendário',
                'gallery': 'Galeria', 'timeline': 'Linha do tempo'}
UNSUPPORTED_FIELDS = {'button', 'created_by', 'file', 'files', 'formula', 'last_edited_by', 'location',
                      'people', 'person', 'place', 'rollup', 'unique_id', 'verification'}
UNSUPPORTED_LAYOUTS = {'chart', 'feed', 'form', 'map'}


def read_manifest(path):
    try:
        with path.open('rb') as source:
            raw = source.read(MAX_MANIFEST_BYTES + 1)
    except OSError:
        raise ValueError('Não foi possível ler o manifesto de estrutura.') from None
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError('O manifesto de estrutura excede 2 MiB.')
    try:
        manifest = json.loads(raw.decode('utf-8-sig'))
    except json.JSONDecodeError as exc:
        raise ValueError(f'JSON inválido na linha {exc.lineno}, coluna {exc.colno}.') from None
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError('O manifesto precisa ser JSON UTF-8 válido.') from None
    if not isinstance(manifest, dict) or not {'pages', 'databases'} <= set(manifest) or set(manifest) - {'pages', 'databases', 'gaps'}:
        raise ValueError('O manifesto precisa conter as listas pages e databases e, opcionalmente, gaps.')
    return manifest


def publish_state_directory(source, destination):
    # POSIX rename() can replace an empty destination directory. Use the system's exclusive rename.
    if os.name == 'nt':
        source.rename(destination)
        return
    libc = CDLL(None, use_errno=True)
    source_name, destination_name = os.fsencode(source), os.fsencode(destination)
    if sys.platform == 'darwin' and hasattr(libc, 'renamex_np'):
        rename = libc.renamex_np
        rename.argtypes = (c_char_p, c_char_p, c_uint)
        result = rename(source_name, destination_name, 0x00000004)  # RENAME_EXCL
    elif sys.platform == 'linux' and hasattr(libc, 'renameat2'):
        rename = libc.renameat2
        rename.argtypes = (c_int, c_char_p, c_int, c_char_p, c_uint)
        result = rename(-100, source_name, -100, destination_name, 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, 'Exclusive directory rename unavailable')
    if result != 0:
        failure = get_errno()
        raise OSError(failure, os.strerror(failure))


def saved_state(directory, identity):
    marker = directory / STATE_MARKER
    database = directory / STATE_DATABASE
    if (directory.is_symlink() or marker.is_symlink() or database.is_symlink()
            or not marker.is_file() or not database.is_file()):
        raise ValueError('O diretório existente não contém um estado da demo reconhecido. Escolha um diretório novo.')
    try:
        with marker.open('rb') as stream:
            previous = json.loads(stream.read(1025))
    except (OSError, ValueError, RecursionError):
        raise ValueError('Não foi possível conferir o marcador do estado da demo.') from None
    if previous != identity:
        raise ValueError('O estado da demo pertence a outro manifesto ou versão. Escolha um diretório novo.')
    return database, None


def prepare_state(directory, manifest, seed_database):
    """Return the SQLite path, creating a fresh state only after a successful seed."""
    directory = directory.expanduser().absolute()
    fingerprint = sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    identity = {'type': 'doers-workspace-preview', 'version': 1, 'manifest_sha256': fingerprint}
    if directory.exists() or directory.is_symlink():
        return saved_state(directory, identity)

    try:
        with TemporaryDirectory(prefix='.doers-workspace-preview-', dir=directory.parent) as pending:
            staging = Path(pending)
            staged_db = staging / STATE_DATABASE
            report = seed_database(staged_db)
            staged_marker = staging / STATE_MARKER
            staged_marker.write_text(json.dumps(identity), encoding='utf-8')
            try:
                publish_state_directory(staging, directory)
            except FileExistsError:
                return saved_state(directory, identity)
    except OSError:
        raise ValueError('Não foi possível criar o estado da demo no diretório indicado.') from None
    return directory / STATE_DATABASE, report


def sequence(value, label):
    if not isinstance(value, list):
        raise ValueError(f'{label} precisa ser uma lista.')
    return value


def indexed(items, label):
    index = {}
    for position, item in enumerate(sequence(items, label), 1):
        key = item.get('key') if isinstance(item, dict) else None
        if not isinstance(key, str) or not key.strip() or len(key) > 256:
            raise ValueError(f'{label}, item {position}, precisa de uma chave válida.')
        if key in index:
            raise ValueError(f'{label}, item {position}, repete uma chave.')
        index[key] = item
    return index


def page_order(pages):
    ordered, visiting = {}, set()

    def visit(key, depth):
        if depth > MAX_PARENT_DEPTH or key in visiting:
            raise ValueError('A hierarquia das páginas contém um ciclo ou excede o limite de níveis.')
        if key in ordered:
            return ordered[key]
        if not isinstance(key, str) or key not in pages:
            raise ValueError('Uma página aponta para um pai ausente no manifesto.')
        visiting.add(key)
        parent = pages[key].get('parent_key')
        if parent is not None and not isinstance(parent, str):
            raise ValueError('parent_key precisa ser uma chave de página ou nulo.')
        level = visit(parent, depth + 1) + 1 if parent is not None else 0
        if level > MAX_PARENT_DEPTH:
            raise ValueError('A hierarquia das páginas excede o limite de níveis.')
        visiting.remove(key)
        ordered[key] = level
        return level

    for key in pages:
        visit(key, 0)
    return ordered.keys()


def prose(kind, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Um título de bloco precisa de texto.')
    return {'type': kind, 'content': [{'type': 'text', 'text': value}]}


class StructureFixture:
    def __init__(self, manifest, request):
        self.request = request
        self.pages = indexed(manifest['pages'], 'pages')
        self.databases = indexed(manifest['databases'], 'databases')
        self.gaps = Counter({'lacunas declaradas na origem': len(sequence(manifest.get('gaps', []), 'gaps'))})
        self.created_pages = {}
        self.created_databases = {}
        self.database_pages = {}
        self.views = {}

    def write(self, operation, body, **ids):
        try:
            return self.request('office_work_' + operation, body=body | {'idempotency_key': str(uuid4())}, **ids)['item']
        except BrokerError as exc:
            raise ValueError(f'A estrutura foi rejeitada em {operation} ({exc.code}). Confira nomes, opções e limites.') from None

    def name(self, value, kind, fallback='Sem título'):
        if value is None or (isinstance(value, str) and not value.strip()):
            self.gaps[f'nomes implícitos de {kind}'] += 1
            return fallback
        if isinstance(value, str) and len(value.strip()) > 160:
            self.gaps[f'nomes de {kind} limitados a 160 caracteres'] += 1
            return value.strip()[:160]
        return value

    def properties(self, fields):
        definitions, ids, labels = [], dict(BUILTIN_FIELDS), {}
        for key, field in indexed(fields, 'fields').items():
            original = field.get('type')
            if not isinstance(original, str):
                raise ValueError('Um campo de base precisa de um tipo de texto.')
            kind = FIELD_ALIASES.get(original, original)
            if kind != original:
                self.gaps[f'campos {original} → {kind}'] += 1
            if kind in BUILTIN_FIELDS:
                ids[key] = kind
                labels[kind] = self.name(field.get('name'), 'campos')
                continue
            target = field.get('relation_database')
            relation = self.created_databases.get(target) if kind == 'relation' and isinstance(target, str) else None
            if kind == 'relation' and relation is None:
                self.gaps['relações sem base importada → texto'] += 1
                kind = 'text'
            if kind not in WORKSPACE_PROPERTY_TYPES:
                label = kind if kind in UNSUPPORTED_FIELDS else 'de tipo incompatível'
                self.gaps[f'campos {label} → texto'] += 1
                kind = 'text'
            field_id = str(uuid4())
            ids[key] = field_id
            options = sequence(field.get('options', []), 'options')
            if options and kind not in ('select', 'multi_select'):
                self.gaps['campos sem suporte a opções → sem opções'] += 1
                options = []
            definition = {'id': field_id, 'name': self.name(field.get('name'), 'campos'), 'type': kind, 'options': options}
            if relation is not None:
                definition['target_database_id'] = relation['id']
            definitions.append(definition)
        return definitions, ids, labels

    def view_config(self, view, field_ids, date_fields):
        config = {}
        if 'visible' in view:
            columns = sequence(view['visible'], 'visible')
            valid = [field_ids.get(field) for field in columns if isinstance(field, str) and field in field_ids]
            self.gaps['colunas visíveis sem campo correspondente'] += len(columns) - len(valid)
            config['visible_properties'] = list(dict.fromkeys(valid))
        rules = sequence(view.get('filters', []), 'filters')
        options = []
        for rule in rules:
            if isinstance(rule, dict) and isinstance(rule.get('field'), str) and rule['field'] in field_ids and 'value' in rule:
                operator, value = rule.get('operator'), rule['value']
                scalar = operator in ('equals', 'not_equals', 'contains') and type(value) in (str, bool, int, float, type(None))
                any_of = operator == 'is_any_of' and isinstance(value, list) and 1 <= len(value) <= 50 and all(isinstance(item, str) for item in value)
                if (scalar or any_of) and len(options) < 20:
                    options.append({'field': field_ids[rule['field']], 'operator': operator, 'value': value})
                    continue
            self.gaps['filtros sem equivalente ou acima do limite'] += 1
        config['filters'] = options

        sorts = []
        for rule in sequence(view.get('sort', []), 'sort'):
            if (isinstance(rule, dict) and isinstance(rule.get('field'), str) and rule['field'] in field_ids
                    and rule.get('direction') in ('asc', 'desc') and len(sorts) < 3):
                sorts.append({'field': field_ids[rule['field']], 'direction': rule['direction']})
            else:
                self.gaps['ordenações sem equivalente ou acima do limite'] += 1
        config['sort'] = sorts
        for key, valid in [('group_by', field_ids.values()), ('calendar_date_field', date_fields), ('timeline_end_field', date_fields)]:
            source_field = view.get(key)
            if source_field is not None:
                field = field_ids.get(source_field) if isinstance(source_field, str) else None
                if field in valid:
                    config[key] = field
                else:
                    self.gaps[f'{key} sem campo correspondente'] += 1
        return config

    def create_databases(self):
        for key, data in self.databases.items():
            body = {'name': self.name(data.get('title'), 'bases')}
            if 'description' in data:
                body['description'] = data['description']
            self.created_databases[key] = self.write('workspace_databases_create', body)
        for key, data in self.databases.items():
            fields, field_ids, labels = self.properties(data.get('fields', []))
            database = self.created_databases[key]
            if fields or labels:
                self.created_databases[key] = self.write('workspace_databases_update', {
                    'properties': fields, 'field_labels': labels, 'expected_revision': database['revision'],
                }, database_id=database['id'])
            date_fields = {'created_at', 'updated_at'} | {prop['id'] for prop in fields if prop['type'] == 'date'}
            self.views[key] = {}
            for view_key, view in indexed(data.get('views', []), 'views').items():
                original = view.get('layout', 'table')
                if not isinstance(original, str):
                    raise ValueError('Uma visualização precisa de um layout de texto.')
                layout = LAYOUT_ALIASES.get(original, original)
                if layout != original:
                    self.gaps[f'visualizações {original} → {layout}'] += 1
                if layout not in WORKSPACE_VIEW_LAYOUTS:
                    label = layout if layout in UNSUPPORTED_LAYOUTS else 'de layout incompatível'
                    self.gaps[f'visualizações {label} → tabela'] += 1
                    layout = 'table'
                config = self.view_config(view, field_ids, date_fields)
                self.views[key][view_key] = self.write('workspace_databases_view_create', {
                    'name': self.name(view.get('name'), 'visualizações', LAYOUT_NAMES.get(layout, 'Visualização')), 'layout': layout, 'config': config,
                }, database_id=database['id'])

    @staticmethod
    def page_link(page_id):
        return {'type': 'workspacePageLink', 'attrs': {'pageId': page_id}}

    @staticmethod
    def view_link(view_id):
        return {'type': 'linkedWorkView', 'attrs': {'viewId': view_id}}

    @staticmethod
    def view_tabs(children):
        if not children:
            raise ValueError('Um conjunto de visualizações precisa de pelo menos uma visualização.')
        return children[0] if len(children) == 1 else {'type': 'workspaceViewTabs', 'content': children}

    def referenced_view(self, block):
        if not isinstance(block, dict) or not isinstance(block.get('database'), str) or not isinstance(block.get('view'), str):
            raise ValueError('Um bloco de visualização precisa das chaves database e view.')
        view = self.views.get(block['database'], {}).get(block['view'])
        if view is None:
            raise ValueError('Um bloco aponta para uma visualização ausente no manifesto.')
        return self.view_link(view['id'])

    def full_database(self, block, parent_id):
        key = block.get('database')
        if not isinstance(key, str) or key not in self.created_databases:
            raise ValueError('Um bloco aponta para uma base ausente no manifesto.')
        database = self.created_databases[key]
        items = block.get('items', block.get('views'))
        if items is None:
            if not self.views[key]:
                self.views[key][''] = self.write('workspace_databases_view_create', {'name': 'Tabela', 'layout': 'table'}, database_id=database['id'])
                self.gaps['bases sem visualização → tabela padrão'] += 1
            children = [self.view_link(view['id']) for view in self.views[key].values()]
        else:
            children = []
            for item in sequence(items, 'items da base'):
                view = item if isinstance(item, dict) else {'view': item}
                if view.get('database', key) != key:
                    raise ValueError('Uma aba da página da base aponta para outra base.')
                children.append(self.referenced_view({'database': key} | view))
        identity = (key, tuple(child['attrs']['viewId'] for child in children))
        if identity not in self.database_pages:
            self.database_pages[identity] = self.write('workspace_pages_create', {
                'title': database['name'], 'parent_id': parent_id, 'database_source_id': database['id'],
                'document': {'type': 'doc', 'content': [self.view_tabs(children)]},
            })
        return self.page_link(self.database_pages[identity]['id'])

    def blocks(self, blocks, page_id, depth=0):
        if depth > 12:
            raise ValueError('Os blocos excedem o limite de aninhamento.')
        content = []
        for block in sequence(blocks, 'blocks'):
            kind = block.get('type') if isinstance(block, dict) else None
            if kind == 'page':
                key = block.get('key')
                if not isinstance(key, str) or key not in self.created_pages:
                    raise ValueError('Um bloco aponta para uma página ausente no manifesto.')
                content.append(self.page_link(self.created_pages[key]['id']))
            elif kind == 'view':
                content.append(self.referenced_view(block))
            elif kind == 'views':
                content.append(self.view_tabs([self.referenced_view(item) for item in sequence(block.get('items'), 'items')]))
            elif kind == 'database':
                content.append(self.full_database(block, page_id))
            elif kind in ('heading', 'toggle'):
                level = block.get('level', 0 if kind == 'toggle' else 2)
                if type(level) is not int or not (0 if kind == 'toggle' else 1) <= level <= 3:
                    raise ValueError('Nível de título inválido.')
                if kind == 'heading':
                    content.append(prose('heading', block.get('text')) | {'attrs': {'level': level}})
                else:
                    children = self.blocks(block.get('blocks', []), page_id, depth + 1)
                    content.append({'type': 'workspaceToggle', 'attrs': {'level': level},
                                    'content': [prose('paragraph', block.get('text')), *children]})
            elif kind == 'divider':
                content.append({'type': 'horizontalRule'})
            elif isinstance(kind, str):
                self.gaps['blocos sem equivalente omitidos'] += 1
            else:
                raise ValueError('Um bloco precisa de um tipo de texto.')
        return content

    def seed(self):
        order = page_order(self.pages)
        self.create_databases()
        for key in order:
            data = self.pages[key]
            parent = self.created_pages.get(data.get('parent_key'))
            body = {'title': self.name(data.get('title'), 'páginas'), 'parent_id': parent['id'] if parent else None}
            if 'appearance' in data:
                body['appearance'] = data['appearance']
            self.created_pages[key] = self.write('workspace_pages_create', body)
        for key, page in self.created_pages.items():
            content = self.blocks(self.pages[key].get('blocks', []), page['id'])
            if content:
                self.write('workspace_pages_update', {'expected_revision': page['revision'], 'document': {'type': 'doc', 'content': content}},
                           page_id=page['id'])
        return {'pages': len(self.created_pages) + len(self.database_pages), 'databases': len(self.created_databases),
                'gaps': {reason: count for reason, count in sorted(self.gaps.items()) if count}}
