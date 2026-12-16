from io import BytesIO
import unittest
import zipfile
from xml.etree import ElementTree

from backend.crm_workbook import build_pipeline_workbook, requested_crm_workbook
from backend.xlsx_preview import preview_xlsx


class CrmWorkbookTests(unittest.TestCase):
    def test_writes_all_stages_counts_and_links_as_excel_cells(self):
        workbook = build_pipeline_workbook({
            'stages': ['Qualificação', 'Proposta', 'Prospecção / nova'],
            'rows': [{'name': '=UNTRUSTED()', 'status': 'proposta', 'crm_contact': 'Maria', 'assignees': ['Ana', 'João'],
                      'value': 1200, 'updated_at': '2026-12-02T08:00:00-03:00', 'next_step': 'Agendar visita',
                      'url': 'https://app.clickup.com/t/task123'}],
        })
        sheets = preview_xlsx(workbook)['sheets']
        self.assertEqual([sheet['name'] for sheet in sheets],
                         ['Resumo', 'Qualificação', 'Proposta', 'Prospecção   nova'])
        self.assertEqual(sheets[0]['sample_rows'][1:], [
            ['Qualificação', '0'], ['Proposta', '1'], ['Prospecção / nova', '0'], ['Total', '1']])
        self.assertEqual(sheets[1]['populated_rows'], 1)
        self.assertEqual(sheets[2]['sample_rows'][1], [
            '=UNTRUSTED()', 'Maria', 'Ana, João', '1200', '2026-12-02T08:00:00-03:00',
            'Agendar visita', 'https://app.clickup.com/t/task123'])
        with zipfile.ZipFile(BytesIO(workbook)) as book:
            proposal = ElementTree.fromstring(book.read('xl/worksheets/sheet3.xml'))
            self.assertEqual(proposal.find('.//{*}c[@r="A2"]').get('t'), 'inlineStr')
            self.assertIsNone(proposal.find('.//{*}f'))
            links = ElementTree.fromstring(book.read('xl/worksheets/_rels/sheet3.xml.rels'))
            self.assertEqual(links[0].get('Target'), 'https://app.clickup.com/t/task123')

    def test_detects_current_requests_for_crm_two_workbook(self):
        self.assertTrue(requested_crm_workbook('Steve, consulta o CRM Comercial 2 e me manda um arquivo Excel.'))
        self.assertTrue(requested_crm_workbook('Exporta o CRM Comercial 2 completo em Excel.'))
        for text in ('Qual é o último lead do CRM Comercial 2?', 'Exporte o CRM Comercial 3 em Excel.',
                     'Não gere o Excel do CRM Comercial 2.', 'Consulte o CRM Comercial 2 e não envie o Excel.',
                     'Como é o Excel do CRM Comercial 2?'):
            self.assertFalse(requested_crm_workbook(text), text)
