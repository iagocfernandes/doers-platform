"""Build the Excel snapshot of a fully read ClickUp pipeline."""
from collections import defaultdict
from io import BytesIO
from math import isfinite
import re
from xml.sax.saxutils import escape, quoteattr
import zipfile


FILENAME = 'CRM_Comercial_2_MidiaPro_Pipeline.xlsx'
MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
_SHEET_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_DOC_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PACKAGE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
_TASK_URL = re.compile(r'https://app\.clickup\.com/t/[A-Za-z0-9_-]{1,180}\Z')
_HEADERS = ('Oportunidade', 'Responsável no CRM', 'Atribuído no ClickUp', 'Valor',
            'Última atualização', 'Próximo passo', 'Link do card')
OPERATION = 'whatsapp_clickup_crm_workbook'
_WORKBOOK_REQUEST = re.compile(
    r'^\s*(?:@?steve(?:\s+gustavão)?[\s,:]+)?(?:por favor[\s,]+)?'
    r'(?:exporta|exporte|gera|gere|faz|faça|me manda|me mande|envia|envie|monta|monte|consulta|'
    r'consulte|quero|me entregue|pode (?:gerar|exportar|enviar|mandar))\b', re.I)
_BUILD_OR_SEND = re.compile(
    r'\b(?:export\w*|ger[ae]\w*|(?:me\s+)?mand[ae]\w*|envi\w*|mont[ae]\w*|'
    r'quero\s+(?:um arquivo|uma planilha|o excel))\b', re.I)


def requested_crm_workbook(message):
    return bool(_WORKBOOK_REQUEST.match(message) and re.search(r'\bcrm\s+comercial\s*2\b', message, re.I)
                and re.search(r'\b(?:xlsx|excel|planilha)\b', message, re.I)
                and _BUILD_OR_SEND.search(message)
                and not re.search(r'\bn[aã]o\s+(?:envie|mande|exporte|gere)\b', message, re.I))


def _cell(ref, value, style):
    if value is None:
        return f'<c r="{ref}" s="{style}"/>'
    if type(value) in (int, float) and isfinite(value):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    content = escape(_CONTROL.sub('', str(value))[:32767])
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{content}</t></is></c>'


def _sheet(archive, index, rows, widths, *, pipeline):
    end_col = chr(64 + len(widths))
    column_markup = ''.join(f'<col min="{col}" max="{col}" width="{width}" customWidth="1"/>'
                            for col, width in enumerate(widths, 1))
    sheets_rows = []
    hyperlinks = []
    for number, row in enumerate(rows, 1):
        row_cells = []
        for col, value in enumerate(row, 1):
            position = f'{chr(64 + col)}{number}'
            link = pipeline and number > 1 and col == len(widths) and isinstance(value, str) and _TASK_URL.fullmatch(value)
            if link:
                hyperlinks.append((position, value))
            style = 1 if number == 1 or not pipeline and number == len(rows) else 2 if link else 0
            row_cells.append(_cell(position, value, style))
        sheets_rows.append(f'<row r="{number}">{"".join(row_cells)}</row>')
    filter_xml = f'<autoFilter ref="A1:{end_col}{len(rows)}"/>' if pipeline else ''
    links_xml = ''
    if hyperlinks:
        links_xml = '<hyperlinks>' + ''.join(
            f'<hyperlink ref="{position}" r:id="link{key}"/>'
            for key, (position, _) in enumerate(hyperlinks, 1)) + '</hyperlinks>'
        relationships = ''.join(
            f'<Relationship Id="link{key}" Type="{_DOC_REL}/hyperlink" Target={quoteattr(url)} TargetMode="External"/>'
            for key, (_, url) in enumerate(hyperlinks, 1))
        archive.writestr(f'xl/worksheets/_rels/sheet{index}.xml.rels',
                         f'<Relationships xmlns="{_PACKAGE_REL}">{relationships}</Relationships>')
    archive.writestr(f'xl/worksheets/sheet{index}.xml',
        f'<worksheet xmlns="{_SHEET_NS}" xmlns:r="{_DOC_REL}">'
        f'<dimension ref="A1:{end_col}{len(rows)}"/>'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f'<cols>{column_markup}</cols><sheetData>{"".join(sheets_rows)}</sheetData>{filter_xml}{links_xml}</worksheet>')


def _sheet_name(stage, used):
    clean = re.sub(r'[\\/*?\[\]:]', ' ', _CONTROL.sub('', stage)).strip().strip("'") or 'Etapa'
    base = clean[:31].rstrip("'")
    name = base
    suffix = 2
    while name.casefold() in used:
        marker = f' ({suffix})'
        name = base[:31-len(marker)].rstrip("'") + marker
        suffix += 1
    used.add(name.casefold())
    return name


def build_pipeline_workbook(pipeline):
    indexed = defaultdict(list)
    for row in pipeline['rows']:
        indexed[row['status'].casefold()].append((
            row['name'], row['crm_contact'], ', '.join(row['assignees']), row['value'], row['updated_at'],
            row['next_step'], row['url'],
        ))
    stages = pipeline['stages']
    if not set(indexed) <= {stage.casefold() for stage in stages}:
        raise ValueError('pipeline_stage_missing')
    used_names = {'resumo'}
    names = ['Resumo', *(_sheet_name(stage, used_names) for stage in stages)]
    summary = [('Etapa', 'Oportunidades'), *((stage, len(indexed[stage.casefold()])) for stage in stages),
               ('Total', len(pipeline['rows']))]
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, mode='w', compression=zipfile.ZIP_DEFLATED) as archive:
        _sheet(archive, 1, summary, (32, 18), pipeline=False)
        for index, stage in enumerate(stages, 2):
            _sheet(archive, index, [_HEADERS, *indexed[stage.casefold()]],
                   (42, 28, 28, 15, 26, 55, 42), pipeline=True)
        labels = ''.join(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="sheet{i}"/>'
                         for i, name in enumerate(names, 1))
        archive.writestr('xl/workbook.xml',
            f'<workbook xmlns="{_SHEET_NS}" xmlns:r="{_DOC_REL}">'
            '<bookViews><workbookView/></bookViews>'
            f'<sheets>{labels}</sheets></workbook>')
        worksheets = ''.join(f'<Relationship Id="sheet{i}" Type="{_DOC_REL}/worksheet" '
                              f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(names) + 1))
        archive.writestr('xl/_rels/workbook.xml.rels',
            f'<Relationships xmlns="{_PACKAGE_REL}">{worksheets}'
            f'<Relationship Id="styles" Type="{_DOC_REL}/styles" Target="styles.xml"/></Relationships>')
        archive.writestr('_rels/.rels',
            f'<Relationships xmlns="{_PACKAGE_REL}">'
            f'<Relationship Id="book" Type="{_DOC_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        content_parts = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                                for i in range(1, len(names) + 1))
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f'{content_parts}</Types>')
        archive.writestr('xl/styles.xml',
            f'<styleSheet xmlns="{_SHEET_NS}">'
            '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font>'
            '<font><u/><color rgb="FF2262A8"/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF243D56"/><bgColor indexed="64"/>'
            '</patternFill></fill></fills><borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
            '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    return buffer.getvalue()
