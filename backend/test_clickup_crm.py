from unittest import TestCase

from backend.clickup_crm import CRM_LIST_ID, _DEAL_VALUE, _OWNER, read_commercial_pipeline
from backend.operations import BrokerError


def task(task_id, **fields):
    return {'id': str(task_id), 'name': f'Oportunidade {task_id}', 'status': {'status': 'Qualificada'}, **fields}


class PipelineTests(TestCase):
    def setUp(self):
        self.meta = {'id': CRM_LIST_ID, 'task_count': 2, 'statuses': [
            {'status': 'Fechada', 'orderindex': 1}, {'status': 'Qualificada', 'orderindex': 0},
        ]}
        self.requests = []

    def read(self, *responses):
        replies = iter([self.meta, *responses])

        def proxy(method, path, body):
            self.assertEqual((method, path), ('POST', '/tools/execute/proxy'))
            self.assertEqual((body['connected_account_id'], body['user_id'], body['method']),
                             ('ca_fixture', 'doers_fixture', 'GET'))
            self.requests.append(body)
            return {'status': 200, 'data': next(replies)}
        return read_commercial_pipeline(proxy, 'ca_fixture', 'doers_fixture')

    def test_full_page_then_final_page_preserves_empty_stage_and_all_fields(self):
        custom = [{'name': 'Valor', 'id': _DEAL_VALUE, 'type': 'currency', 'value': '0'},
                  {'name': 'Responsável', 'id': _OWNER, 'type': 'short_text', 'value': 'Contato'}]
        first = task(0, custom_fields=custom, date_updated='1795388400000', assignees=[
            {'username': 'Ana'}, {'username': 'Bruno'}], description='Registro\nPróximo passo: Retornar na terça.')
        other = task(100, status={'status': 'Externa'}, custom_fields=custom)
        pipeline = self.read({'tasks': [first, *(task(i) for i in range(1, 100))], 'last_page': False},
                             {'tasks': [other], 'last_page': True})
        self.assertEqual(len(pipeline['rows']), 101)
        self.assertEqual(pipeline['stages'], ['Qualificada', 'Fechada', 'Externa'])
        self.assertEqual(pipeline['rows'][0], {
            'name': 'Oportunidade 0', 'status': 'Qualificada', 'value': 0, 'assignees': ['Ana', 'Bruno'],
            'crm_contact': 'Contato',
            'updated_at': '2026-11-22T20:00:00-03:00', 'next_step': 'Retornar na terça.',
            'url': 'https://app.clickup.com/t/0',
        })
        self.assertEqual(pipeline['rows'][-1]['assignees'], [])
        self.assertEqual(pipeline['rows'][-1]['crm_contact'], 'Contato')
        for page, req in enumerate(self.requests[1:]):
            params = {p['name']: p['value'] for p in req['parameters']}
            self.assertEqual(params, {'page': str(page), 'order_by': 'id', 'archived': 'false',
                                      'include_closed': 'true', 'include_timl': 'true', 'subtasks': 'false'})
            self.assertEqual(req['endpoint'], f'https://api.clickup.com/api/v2/list/{CRM_LIST_ID}/task')

    def test_missing_marker_reads_through_empty_page(self):
        result = self.read({'tasks': [task(1)]}, {'tasks': [task(2)]}, {'tasks': []})
        self.assertEqual(len(result['rows']), 2)

    def test_empty_pipeline_retains_stages(self):
        self.assertEqual(self.read({'tasks': [], 'last_page': True}),
                         {'stages': ['Qualificada', 'Fechada'], 'rows': []})

    def test_explicit_next_actions_only(self):
        checklist = {'name': 'Próximos passos', 'items': [{'name': 'Já feito', 'resolved': True},
                                                        {'name': 'Ligar', 'resolved': False}]}
        custom = {'name': '23. Próxima ação', 'type': 'short_text', 'value': 'Agendar reunião'}
        tasks = [task(1, custom_fields=[custom], checklists=[checklist]), task(2, checklists=[checklist]),
                 task(3, description='Texto comum', checklists=[dict(checklist, name='Checklist geral')])]
        rows = self.read({'tasks': tasks, 'last_page': True})['rows']
        self.assertEqual([r['next_step'] for r in rows], ['Agendar reunião', 'Ligar', None])
        self.assertIsNone(rows[-1]['value'])

    def test_incomplete_or_duplicate_page_fails_without_partial_export(self):
        for bad in ({'tasks': [task(1)], 'last_page': True}, {'tasks': [], 'last_page': False},
                    {'tasks': [], 'last_page': 'yes'}, {'last_page': True}, {'tasks': [{}], 'last_page': True}):
            with self.subTest(bad=bad), self.assertRaises(BrokerError):
                self.read({'tasks': [task(1)], 'last_page': False}, bad)

    def test_wrong_list_rejected_before_reading_cards(self):
        self.meta['id'] = '1234'
        with self.assertRaises(BrokerError):
            self.read()
        self.assertEqual(len(self.requests), 1)
