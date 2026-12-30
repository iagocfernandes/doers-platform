"""Bounded protocol to the private Hermes command broker. No shell or user paths."""
import json
import re
import socket
import time
from copy import deepcopy
from threading import RLock
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from backend.hermes import SourceError
from backend.service_protocol import CONTROL_PROTOCOL, CONTROL_WRITE_OPERATIONS

MAX_MESSAGE = 2 * 1024 * 1024
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z")

def validate_change(body, prompt_limit=None):
    if not isinstance(body, dict) or set(body) - {'enabled', 'name', 'schedule', 'prompt', 'revision', 'idempotency_key'}:
        raise ValueError('invalid_fields')
    if not re.fullmatch(r'[a-f0-9]{64}', body.get('revision', '') if isinstance(body.get('revision'), str) else ''):
        raise ValueError('revision_required')
    if str(UUID(body.get('idempotency_key', ''))) != body['idempotency_key']:
        raise ValueError('idempotency_required')
    if not set(body).intersection({'enabled', 'name', 'schedule', 'prompt'}):
        raise ValueError('change_required')
    if 'enabled' in body and set(body).intersection({'name', 'schedule', 'prompt'}):
        raise ValueError('separate_lifecycle_change')
    if 'enabled' in body and type(body['enabled']) is not bool:
        raise ValueError('invalid_enabled')
    if 'name' in body and (not isinstance(body['name'], str) or not 1 <= len(body['name'].strip()) <= 160 or
                           any(ord(c) < 32 for c in body['name'])):
        raise ValueError('invalid_name')
    if 'schedule' in body:
        validate_schedule(body['schedule'])
    if 'prompt' in body:
        from backend.agent_admin import MAX_PROMPT, validate_prompt
        validate_prompt(body['prompt'], prompt_limit or MAX_PROMPT)
    return body

def validate_schedule(value):
    if (not isinstance(value, dict) or set(value) != {'expression', 'timezone'} or
            not isinstance(value['expression'], str) or len(value['expression']) > 100 or
            len(value['expression'].split()) != 5 or
            not re.fullmatch(r'[A-Za-z0-9*?,/ \-]+', value['expression']) or
            not isinstance(value['timezone'], str) or len(value['timezone']) > 80):
        raise ValueError('invalid_schedule')
    try:
        ZoneInfo(value['timezone'])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError('invalid_timezone') from None
    return value

class _ServiceInfoCache:
    def __init__(self):
        self.lock = RLock()
        self.expires_at = 0
        self.data = None


class OperationClient:
    # An action in a connected app waits for that app. The service behind it gives up first, at 44 seconds.
    operation_timeouts = {'connected_action': 53}
    _service_info_cache = {}

    def __init__(self, socket_path):
        self.socket_path = str(socket_path)

    def service_info(self):
        """Return control metadata, or None for a broker without a version."""
        cache = self._service_info_cache.setdefault(self.socket_path, _ServiceInfoCache())
        with cache.lock:
            if time.monotonic() >= cache.expires_at:
                try:
                    # Keep the argument slots for old brokers. They reject the absent binding.
                    data = self.request('service_info', None, None)
                except BrokerError as exc:
                    if exc.code not in ('not_found', 'invalid_change', 'unknown_operation'):
                        raise
                    data = None
                if data is not None and (data.get('service') != 'control' or type(data.get('protocol')) is not int):
                    data = None
                cache.data = data
                cache.expires_at = time.monotonic() + 60
            return deepcopy(cache.data)

    def request(self, operation, organization_id, agent_id, **kwargs):
        if operation in CONTROL_WRITE_OPERATIONS:
            info = self.service_info()
            if info is None or info['protocol'] != CONTROL_PROTOCOL:
                raise BrokerError('service_version_mismatch')
        payload = dict(operation=operation, organization_id=organization_id, agent_id=agent_id, **kwargs)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(self.operation_timeouts.get(operation, 2 if operation == 'service_info' else 12))
                stream.connect(self.socket_path)
                stream.sendall(json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode() + b'\n')
                chunks = bytearray()
                while b'\n' not in chunks and len(chunks) <= MAX_MESSAGE:
                    chunk = stream.recv(min(65536, MAX_MESSAGE + 1 - len(chunks)))
                    if not chunk:
                        break
                    chunks.extend(chunk)
                if len(chunks) > MAX_MESSAGE or not chunks.endswith(b'\n'):
                    raise ValueError('Invalid response')
                result = json.loads(chunks)
            if not isinstance(result, dict):
                raise ValueError('Invalid response')
            if result.get('error'):
                error = result['error']
                if not isinstance(error, dict):
                    raise ValueError('Invalid response')
                raise BrokerError(error.get('code', 'broker_unavailable'), error.get('status', 503))
            if not isinstance(result.get('data'), dict):
                raise ValueError('Invalid response')
            return result['data']
        except (OSError, ValueError, TypeError):
            cache = self._service_info_cache.get(self.socket_path)
            if cache is not None:
                with cache.lock:
                    cache.expires_at = 0
            raise BrokerError('broker_unavailable', 503) from None

class BrokerError(SourceError):
    def __init__(self, code, status=503):
        self.status = status
        super().__init__(code, {
            'profile_revision_conflict': 'Este agente mudou. Atualize os dados antes de salvar.',
            'profiles_not_configured': 'A personalização deste espaço ainda não está disponível.',
            'profile_limit': 'O escritório comporta dez agentes visíveis. Oculte um agente antes de criar outro.',
            'profile_unavailable': 'O Hermes ainda não confirmou este perfil. Atualize e tente novamente.',
            'integration_authorization_required': 'Esta integração precisa de uma autorização própria antes de ser importada.',
            'integration_policy_unsupported': 'O Hermes não confirmou a restrição de ferramentas. A alteração não foi aplicada.',
            'profile_policy_unsupported': 'O Hermes não confirmou a restrição de ferramentas. A alteração não foi aplicada.',
            'stale_revision': 'A rotina mudou. Atualize os dados antes de salvar.',
            'memory_duplicate': 'Esta informação já está guardada na memória.',
            'memory_unsupported': 'O Hermes instalado ainda não permite esta alteração pelo painel.',
            'memory_sensitive': 'Esta memória contém informação de acesso e não pode ser salva pelo painel.',
            'memory_rejected': 'O Hermes recusou a alteração. Revise o texto e o limite de memória.',
            'routine_unsupported': 'O Hermes instalado ainda não permite criar ou excluir rotinas pelo painel.',
            'routine_sensitive': 'O texto parece conter senha ou chave de acesso. Retire essa informação para continuar.',
            'routine_limit': 'Este canal chegou ao limite de rotinas. Exclua uma ou use outro canal.',
            'routine_test_busy': 'Seu teste anterior ainda está rodando. Aguarde o resultado antes de testar de novo.',
            'routine_off': 'Esta rotina está desligada. Ligue antes de publicar.',
            'routine_destination_unavailable': 'Este destino não está disponível para o agente. Escolha outro destino.',
            'process_unknown': 'Esta skill mudou ou não está mais instalada. Atualize a lista.',
            'process_protected': 'Esta skill é essencial para o agente e não pode ser desativada.',
            'process_config_unsupported': 'A configuração de skills deste agente não pôde ser alterada com segurança.',
            'learning_unsupported': 'O Hermes instalado ainda não oferece o histórico de aprendizados ao painel.',
            'learning_stale': 'Este aprendizado mudou. Atualize a lista e confira antes de tentar novamente.',
            'learning_locked': 'Esta skill está protegida e não pode ser alterada por aqui.',
            'learning_ambiguous': 'Existe mais de uma versão desta skill, ou o nome dela difere da pasta. Nada foi mudado.',
            'learning_busy': 'O agente está alterando esta skill agora. Tente novamente em instantes.',
            'learning_official': 'Esta skill é uma regra oficial da empresa. Só o dono muda, em Regras oficiais.',
            'rule_stale': 'Esta regra ou esta skill mudou. Atualize e confira antes de tentar novamente.',
            'rule_missing': 'Esta skill não está em uso neste agente.',
            'rule_ambiguous': 'Existe mais de uma skill com este nome. Nada foi mudado.',
            'rule_protected': 'Esta skill é essencial para o agente e não pode virar regra oficial.',
            'rule_changed': 'O texto em uso está diferente do aprovado. Restaure ou aprove o que está em uso antes de editar.',
            'rule_changed_there': 'O texto em uso nesse agente está diferente do aprovado ou tem nome repetido. Abra o agente, confira e decida lá.',
            'rule_agent_has_skill': 'Esse agente já tem uma skill com este nome. Nada foi mudado.',
            'rule_origin': 'A regra nasceu nesse agente. Para tirar de lá, ela precisa deixar de ser oficial.',
            'rule_unchanged': 'O texto é igual ao aprovado. Nada foi mudado.',
            'rule_sensitive': 'O texto parece conter senha ou chave de acesso. Retire essa informação para continuar.',
            'rule_unsupported_files': 'Os arquivos desta skill não podem ser conferidos com segurança pelo painel. Nada foi mudado.',
            'rule_lock_unreadable': 'O registro de travas do Hermes está ilegível. Nada foi mudado. Fale com a Doers.',
            'rule_rejected': 'O Hermes recusou o texto. Nada foi mudado.',
            'rule_suggestion_closed': 'Esta sugestão já foi respondida. Atualize a lista.',
            'rule_too_many_suggestions': 'Há sugestões demais em aberto. Peça ao dono para responder algumas antes.',
            'learning_rejected': 'O Hermes recusou a alteração. Nada foi mudado.',
            'idempotency_conflict': 'Esta solicitação já foi usada para outra alteração.',
            'pending_command': 'A alteração anterior precisa de conferência antes de uma nova tentativa.',
            'invalid_change': 'Confira os dados informados.',
            'routine_terminal': 'Esta rotina foi concluída e não pode ser reativada.',
            'profile_archived': 'Esta conversa pertence a um agente arquivado. Abra uma nova conversa com o Steve.',
            'not_found': 'Este recurso não está disponível para sua conta.',
            'service_version_mismatch': 'O painel e o serviço de controle estão em versões diferentes. Conclua a publicação antes de alterar.',
            'broker_unavailable': 'O controle deste agente está temporariamente indisponível.',
            'lock_unavailable': 'O agente está atualizando as rotinas. Tente novamente.',
            'agent_room_full': 'O espaço de arquivos deste agente está cheio. Exclua conversas antigas com ele para liberar espaço e tente de novo.',
            'native_office_unavailable': 'O Hermes ainda não confirmou esta operação. O Office preservou a solicitação para conferir o resultado com segurança.',
            'invalid_media': 'Confira o nome e o tipo do arquivo antes de enviar.',
            'unsupported_media_type': 'Este formato de arquivo não é aceito. Use documentos, imagens ou áudios.',
            'invalid_media_content': 'O conteúdo do arquivo não corresponde ao formato informado.',
            'media_size_limit': 'Os anexos da mensagem podem somar até 20 MB, em no máximo cinco arquivos.',
            'media_quota': 'O espaço reservado para anexos chegou ao limite. Remova anexos pendentes ou fale com a Doers.',
            'media_offset_conflict': 'O envio foi interrompido. Remova o anexo e envie novamente.',
            'media_incomplete': 'O arquivo ainda não terminou de ser enviado.',
            'media_checksum_mismatch': 'O arquivo chegou incompleto ou foi alterado. Envie novamente.',
            'media_already_attached': 'Este anexo já pertence a uma mensagem. Selecione o arquivo novamente para outro envio.',
            'office_busy': 'Aguarde a execução atual terminar. Um dos perfis ainda está ocupado.',
            'office_steer_refused': 'O agente não pode receber orientação agora. Seu texto continua aqui: tente de novo em instantes ou envie quando ele terminar.',
            'office_result_stale': 'O resultado da reunião mudou. Atualize antes de marcar como revisado.',
            'office_round_stale': 'A rodada da reunião mudou ou ainda está em execução. Atualize antes de encerrar.',
            'office_limit': 'O Office atingiu o limite de conversas ou execuções simultâneas.',
            'channel_name_invalid': 'Use de 2 a 40 letras, números, hífen ou sublinhado no nome do canal.',
            'channel_name_taken': 'Já existe um canal com esse nome.',
            'channel_archived': 'Este canal foi arquivado. Ainda dá para ler, mas não para escrever.',
            'channel_not_yours': 'Só quem criou o canal ou o dono da empresa pode mudar isso.',
            'channel_limit': 'O limite de canais ou de mensagens deste canal foi atingido. Arquive um canal ou crie outro.',
            'thread_limit': 'Este tópico chegou ao limite de respostas. Comece outro no canal.',
            'channel_agent_busy': 'Um dos agentes ainda está respondendo ao seu pedido anterior neste tópico. Aguarde ou interrompa.',
            'post_not_yours': 'Só quem escreveu ou o dono da empresa pode remover esta mensagem.',
            'call_not_yours': 'Só quem chamou o agente pode decidir isso.',
            'office_approval_stale': 'Esta aprovação mudou. Atualize a conversa antes de responder.',
            'work_block_not_found': 'O bloco mudou ou não existe nesta página. Atualize a tarefa antes de editar.',
            'work_revision_conflict': 'Este trabalho mudou. Confira a versão atual antes de salvar.',
            'workspace_page_attachments_unsupported': 'O envio de arquivos está disponível nas páginas de tarefas.',
            'workspace_home_shared': 'A home é de toda a empresa, e a página acima dela também precisa ser. Escolha outra home antes.',
            'workspace_home_required': 'Esta página é a home da empresa, ou está acima dela. Escolha outra home antes de mandar para a lixeira.',
            'workspace_restore_base': 'A base deste item também está na lixeira. Restaure a base primeiro.',
            'workspace_access_conflict': 'Nem todos que veem este item podem abrir o que ele mostra.',
            'workspace_access_not_yours': 'Só quem criou este item ou o dono da empresa pode fechar o que hoje é visto por todos.',
            'workspace_access_above': 'O lugar onde esta página está é visto por menos gente. Mova a página antes de abrir para mais pessoas.',
            'workspace_access_records': 'Esta base tem registros fechados a algumas pessoas. Eles não acompanham a mudança.',
            'workspace_view_trashed': 'A base desta visualização está na lixeira.',
            'workspace_view_restricted': 'Esta visualização é de uma base restrita.',
            'workspace_database_schema_conflict': 'A coluna ainda é usada em registros ou visualizações. Confira os usos antes de alterar a estrutura.',
            'work_outcome_required': 'Registre a entrega ou vincule um resultado antes de concluir.',
            'work_limit': 'O espaço de trabalho chegou ao limite. Fale com a Doers para ampliar.',
            'office_work_limit': 'O espaço de trabalho chegou ao limite. Fale com a Doers para ampliar.',
            'work_delivery_stale': 'Esta entrega não é mais a versão atual disponível para aprovação. Atualize a tarefa.',
            'work_delivery_required': 'Esta tarefa ainda não tem uma entrega para revisar.',
            'work_mention_unavailable': 'Esta pessoa ou agente não está disponível nesta organização. Atualize a lista de menções.',
            'work_mention_required': 'Inclua a menção explícita ao agente selecionado no comentário.',
            'work_execution_active': 'Esta tarefa tem uma execução ativa. Cancele a execução antes de alterar as instruções ou o responsável.',
            'work_execution_terminal': 'A execução já terminou ou a tarefa foi encerrada. Atualize os dados antes de continuar.',
            'work_execution_profile_required': 'Escolha um agente responsável antes de executar ou agendar esta tarefa.',
            'work_execution_output_missing': 'O agente terminou sem registrar uma entrega. Confira a conversa da execução.',
        }.get(code, 'Não foi possível concluir esta alteração.'))
