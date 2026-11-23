import io
import unittest
import zipfile

from backend.xlsx_preview import XlsxPreviewError, preview_xlsx


WORKBOOK = '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>%s</sheets></workbook>'''
RELS = '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'''


def workbook(parts, sheets):
    """Build a deliberately tiny XLSX package for parser tests."""
    buffer = io.BytesIO()
    sheet_xml = ''.join('<sheet name="%s" sheetId="%s" r:id="rId%s"%s/>' % (name, index, index, state)
                        for index, (name, state, _) in enumerate(sheets, 1))
    relationships = ''.join('<Relationship Id="rId%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%s.xml"/>' % (index, index)
                            for index, _ in enumerate(sheets, 1))
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('xl/workbook.xml', WORKBOOK % sheet_xml)
        archive.writestr('xl/_rels/workbook.xml.rels', RELS % relationships)
        for index, (_, _, xml) in enumerate(sheets, 1):
            archive.writestr('xl/worksheets/sheet%s.xml' % index, xml)
        for name, value in parts.items():
            archive.writestr(name, value)
    return buffer.getvalue()


class XlsxPreviewTests(unittest.TestCase):
    def test_scans_visible_sheets_and_marks_only_sample_as_truncated(self):
        first = '<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Nome</t></is></c><c r="I1"><v>9</v></c></row><row r="12"><c r="B12"><v>12</v></c></row></sheetData></worksheet>'
        hidden = '<worksheet><sheetData><row r="1"><c r="A1"><v>ignored</v></c></row></sheetData></worksheet>'
        result = preview_xlsx(workbook({}, [('Dados', '', first), ('Oculta', ' state="hidden"', hidden)]))
        self.assertTrue(result['complete'])
        self.assertTrue(result['truncated'])
        self.assertEqual(result['sheets'], [{
            'name': 'Dados', 'populated_rows': 2, 'populated_cells': 3, 'max_row': 12, 'max_column': 9,
            'sample_rows': [['Nome'], [], [], [], [], [], [], [], [], []], 'sample_truncated': True, 'complete': True,
        }])

    def test_named_hidden_sheet_and_formula_are_read_without_calculation(self):
        xml = '<worksheet><sheetData><row r="1"><c r="A1"><f>SUM(B1:B2)</f><v>999</v></c></row></sheetData></worksheet>'
        result = preview_xlsx(workbook({}, [('Privada', ' state="hidden"', xml)]), 'Privada')
        self.assertEqual(result['sheets'][0]['sample_rows'], [['=SUM(B1:B2)']])
        self.assertFalse(result['truncated'])

    def test_shared_strings_are_resolved(self):
        shared = '<sst><si><t>Olá</t></si><si><r><t>mundo</t></r></si></sst>'
        xml = '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row></sheetData></worksheet>'
        result = preview_xlsx(workbook({'xl/sharedStrings.xml': shared}, [('Dados', '', xml)]))
        self.assertEqual(result['sheets'][0]['sample_rows'], [['Olá', 'mundo']])

    def test_rejects_external_or_unsafe_parts(self):
        data = workbook({}, [('Dados', '', '<worksheet/>')])
        with self.assertRaisesRegex(XlsxPreviewError, 'sheet_not_found'):
            preview_xlsx(data, 'Ausente')
        bad = io.BytesIO()
        with zipfile.ZipFile(bad, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types/>')
            archive.writestr('xl/workbook.xml', WORKBOOK % '<sheet name="Dados" r:id="rId1"/>')
            archive.writestr('xl/_rels/workbook.xml.rels', RELS % '<Relationship Id="rId1" Type="x/worksheet" TargetMode="External" Target="https://example.test"/>')
        with self.assertRaises(XlsxPreviewError):
            preview_xlsx(bad.getvalue())

    def test_rejects_doctype_xml(self):
        xml = '<!DOCTYPE worksheet [<!ENTITY boom "x">]><worksheet><sheetData><row r="1"><c r="A1"><v>&boom;</v></c></row></sheetData></worksheet>'
        with self.assertRaisesRegex(XlsxPreviewError, 'unsafe_xlsx_xml'):
            preview_xlsx(workbook({}, [('Dados', '', xml)]))


if __name__ == '__main__':
    unittest.main()
