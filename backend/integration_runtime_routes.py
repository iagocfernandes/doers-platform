"""Authenticated opt-in integration runtime projection. No transport is created here."""
import json
from urllib.parse import parse_qsl, urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.integration_configurations import MAX_BODY, SCOPE_KEYS, uuid
from backend.operations import BrokerError
from backend.integration_runtime import _json, TOOL_NAME
from backend.platform import failure

ACTIONS = {'authorize', 'complete-authorization', 'verify', 'execute', 'disconnect'}
STATES = {'configured', 'authorization_pending', 'authorized', 'verified', 'error', 'disconnected', 'expired'}


def runtime_body(value, action):
    try:
        _json(value,MAX_BODY)
    except BrokerError:
        raise ValueError('Invalid JSON') from None
    expected = {'expected_revision', 'idempotency_key'}
    if action == 'complete-authorization':
        expected |= {'attempt_id', 'state', 'code'}
    if action == 'execute':
        expected |= {'tool_name', 'arguments', 'approved'}
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError('Invalid request fields')
    uuid(value['idempotency_key'])
    if type(value['expected_revision']) is not int or not 1 <= value['expected_revision'] < 2147483647:
        raise ValueError('Invalid revision')
    if action == 'complete-authorization':
        uuid(value['attempt_id'])
        for key, maximum in [('state', 256), ('code', 2048)]:
            if (not isinstance(value[key], str) or not 1 <= len(value[key]) <= maximum or
                    any(ord(char) < 32 or ord(char) == 127 for char in value[key])):
                raise ValueError('Invalid authorization')
    if action == 'execute':
        if (not isinstance(value['tool_name'], str) or not 1 <= len(value['tool_name']) <= 128 or
                not isinstance(value['arguments'], dict) or type(value['approved']) is not bool or
                len(json.dumps(value['arguments'],separators=(',',':'),allow_nan=False).encode()) > 4096):
            raise ValueError('Invalid execution')
    if len(_json(value,MAX_BODY).encode()) > MAX_BODY:
        raise ValueError('Invalid size')
    return value


def authorization_url(value):
    if not isinstance(value, str) or len(value) > 8192 or any(char.isspace() for char in value):
        raise ValueError('Invalid authorization URL')
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('Invalid authorization URL')
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    allowed = {'response_type', 'client_id', 'redirect_uri', 'scope', 'state', 'code_challenge', 'code_challenge_method', 'resource'}
    if len(pairs) != len(dict(pairs)) or any(key not in allowed for key, _ in pairs):
        raise ValueError('Invalid authorization parameters')
    params = dict(pairs)
    if params.get('response_type') != 'code' or params.get('code_challenge_method') != 'S256':
        raise ValueError('Invalid authorization parameters')
    return value


def public_runtime(data, scope, role):
    """A runtime never gets to return a token/native object through the HTTP bridge."""
    try:
        if not isinstance(data, dict) or any(data.get(key) != item for key, item in zip(SCOPE_KEYS, scope)):
            raise ValueError('Invalid runtime scope')
        result = dict(zip(SCOPE_KEYS, scope), runtime_available=data.get('runtime_available', True) is True,
                      read_only=role not in ('owner', 'operator'))
        def connection(row):
            uuid(row['id'])
            if (type(row['revision']) is not int or row['revision'] < 1 or row['state'] not in STATES or
                    row['verification'] not in ('verified','not_verified') or (row['state']=='verified') != (row['verification']=='verified') or not isinstance(row.get('tools', []), list)):
                raise ValueError('Invalid runtime state')
            tools = []
            for tool in row.get('tools', []):
                if (not isinstance(tool, dict) or not isinstance(tool.get('name'), str) or not TOOL_NAME.fullmatch(tool['name']) or
                        not isinstance(tool.get('description', ''), str) or len(tool.get('description', '')) > 1000 or
                        not isinstance(tool.get('input_schema'), dict)):
                    raise ValueError('Invalid tool metadata')
                tools.append({key: tool.get(key, '') for key in ('name', 'description', 'input_schema')})
            return dict(id=row['id'], revision=row['revision'], state=row['state'], verification=row['verification'],
                        tools=tools, tool_count=row.get('tool_count', len(tools)), requires_approval=True)
        if 'connections' in data:
            if not isinstance(data['connections'], list) or len(data['connections']) > 24:
                raise ValueError('Invalid runtime collection')
            result['connections'] = [connection(row) for row in data['connections']]
        if 'connection' in data:
            result['connection'] = connection(data['connection'])
        if role in ('owner', 'operator') and 'authorization' in data:
            auth = data['authorization']
            uuid(auth['attempt_id'])
            result['authorization'] = dict(attempt_id=auth['attempt_id'], url=authorization_url(auth['url']), expires_at=auth['expires_at'])
        if role in ('owner', 'operator') and 'execution' in data:
            execution = data['execution']
            uuid(execution['id'])
            if execution['status'] not in ('complete', 'completed', 'pending', 'unknown', 'failed'):
                raise ValueError('Invalid execution state')
            result['execution'] = dict(id=execution['id'], status='completed' if execution['status']=='complete' else execution['status'])
            if execution['status'] in ('complete', 'completed') and 'result' in execution:
                result['execution']['result'] = execution['result']
        if len(_json(result,MAX_BODY).encode()) > MAX_BODY:
            raise ValueError('Runtime response too large')
        return result
    except (ValueError, TypeError, KeyError, AttributeError, BrokerError):
        raise BrokerError('integration_response_invalid', 503) from None


def register_runtime_routes(app, *, agent_context, member_role, bindings):
    from backend.tenant_integrations import PROFILE, browser_boundary
    def invoke(operation, request, org, agent, profile, identifier=None, body=None):
        context = agent_context(request, org, agent, mutate=body is not None)
        user, token, org, agent = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org)
        if not isinstance(profile, str) or not PROFILE.fullmatch(profile):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente.')
        if body is not None and role not in ('owner', 'operator'):
            raise failure(403, 'operator_required', 'Seu acesso permite apenas consultar as integrações.')
        scope = (org, agent, profile)
        client = bindings.integration_configuration_client(org, agent) if bindings is not None and hasattr(bindings, 'integration_configuration_client') else None
        if client is None:
            client = bindings.integration_client(org, agent) if bindings is not None and hasattr(bindings, 'integration_client') else None
        if client is None:
            if operation == 'integration_runtime_snapshot':
                return dict(zip(SCOPE_KEYS, scope), runtime_available=False, read_only=role not in ('owner', 'operator'), connections=[])
            raise failure(503, 'integration_runtime_unavailable', 'A execução de integrações não está habilitada neste ambiente.')
        kwargs = dict(profile_id=profile, actor_id=user['id'])
        if identifier is not None:
            kwargs['configuration_id'] = identifier
        if body is not None:
            kwargs['body'] = body
        try:
            result = client.request(operation, org, agent, **kwargs)
            # Membership is checked again after provider work; no secret leaves this bridge.
            if body is not None:
                agent_context(request, org, agent, mutate=True)
            return public_runtime(result, scope, role)
        except BrokerError as error:
            code = error.code if error.code.startswith('integration_') or error.code in ('not_found','revision_conflict','idempotency_conflict','profile_unsupported') else 'integration_unavailable'
            status = error.status if error.status in (400,401,403,404,409,413,429,502,503,504) else 503
            messages = {
                'integration_approval_required': 'Confirme a ação antes de executar a ferramenta.',
                'integration_runtime_unavailable': 'A execução de integrações não está habilitada neste ambiente.',
                'integration_authorization_required': 'Autorize a conta antes de verificar a conexão.',
                'integration_result_unknown': 'O resultado não foi confirmado. Não repita a execução antes da conferência.',
                'integration_execution_uncertain': 'O resultado não foi confirmado. Não repita a execução antes da conferência.',
                'integration_invalid_catalog': 'O servidor retornou ferramentas com um formato ainda não suportado.',
                'integration_redirect_not_allowed': 'A URL de retorno precisa estar autorizada para este ambiente.',
                'revision_conflict': 'A configuração mudou. Atualize antes de continuar.',
            }
            raise failure(status, code, messages.get(code, 'Não foi possível concluir a operação da integração. Confira o estado antes de tentar novamente.')) from None
    def response(value):
        return JSONResponse(value, headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
    @app.get('/api/agents/{agent_id}/integrations/runtime')
    async def runtime_snapshot(agent_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request)
        return response(await run_in_threadpool(invoke,'integration_runtime_snapshot',request,organization_id,agent_id,profile_id))
    @app.get('/api/agents/{agent_id}/integrations/configurations/{configuration_id}/runtime')
    async def runtime_status(agent_id: str, configuration_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request)
        try: uuid(configuration_id)
        except ValueError: raise failure(404,'not_found','Esta integração não está disponível.') from None
        return response(await run_in_threadpool(invoke,'integration_runtime_status',request,organization_id,agent_id,profile_id,configuration_id))
    @app.post('/api/agents/{agent_id}/integrations/configurations/{configuration_id}/{action}')
    async def runtime_action(agent_id: str, configuration_id: str, action: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request, mutate=True)
        if action not in ACTIONS:
            raise failure(404,'not_found','Esta ação não está disponível.')
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>MAX_BODY:
                raise failure(413,'invalid_change','A solicitação excedeu o limite permitido.')
            raw.extend(chunk)
        try:
            uuid(configuration_id)
            body = runtime_body(json.loads(raw), action)
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            raise failure(400,'invalid_change','Confira os dados da operação.') from None
        operation = 'integration_runtime_'+('complete' if action=='complete-authorization' else action)
        return response(await run_in_threadpool(invoke,operation,request,organization_id,agent_id,profile_id,configuration_id,body))
