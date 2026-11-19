"""Disposable local conversation server with a scripted handoff and no external AI."""
import importlib.util
import json
import os
from pathlib import Path

import httpx

base_path = Path(__file__).resolve().parents[1] / 'scripts/serve-ui-fixture.py'
spec = importlib.util.spec_from_file_location('office_fixture', base_path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.PORT = int(os.environ.get('DOERS_CONVERSATIONS_FIXTURE_PORT', '4206'))
fixture.ORGS[0]['name'] = 'Fazenda Lagoa · teste'
upstream = fixture.upstream


def directory(request):
    if request.url.path == '/rest/v1/rpc/organization_work_members' and fixture.identity(request.headers) == fixture.U:
        return httpx.Response(200, json=[{'id': fixture.U, 'name': 'João', 'role': 'owner'}])
    return upstream(request)


class FarmNative(fixture.FixtureNativeOffice):
    def request(self, profile, method, run_id=None, action=None, body=None, key=None):
        response = super().request(profile, method, run_id, action, body, key)
        if method == 'POST' and run_id is None:
            prompt = (body or {}).get('input', '').lower()
            if 'organizar a semana da fazenda' in prompt:
                self.runs[response['run_id']]['weekly_plan'] = True
            elif 'estoque de ração' in prompt:
                self.runs[response['run_id']]['farm'] = True
        elif response.get('status') == 'completed' and self.runs[run_id].get('weekly_plan'):
            response['output'] = ('Qual decisão da fazenda precisa de você primeiro nesta semana? '
                                  'Posso pedir a Operações que confira o estoque de ração e traga '
                                  'a necessidade de reposição aqui para você revisar.')
        elif response.get('status') == 'completed' and self.runs[run_id].get('farm'):
            if profile == 'default':
                values = dict(intent='run_now', title='Conferir estoque de ração',
                              description='Conferir o estoque de ração da fazenda de teste.',
                              expected_delivery='Dias de cobertura e reposição necessária.',
                              assignee_profile_id='ops-operator', assignee_user_id=None,
                              due_at=None, execute_at=None, timezone='America/Sao_Paulo')
                response['output'] = ('Vou pedir a Operações para conferir o estoque.\n```work-action\n'
                                      + json.dumps(values) + '\n```')
            elif profile == 'ops-operator':
                response['output'] = 'Na simulação, o estoque cobre 6 dias. Repor 12 sacos até sexta.'
        return response


if __name__ == '__main__':
    os.environ["DOERS_CONVERSATIONS_PILOT_ORGS"] = fixture.A
    fixture.upstream = directory
    fixture.FixtureNativeOffice = FarmNative
    fixture.main()
