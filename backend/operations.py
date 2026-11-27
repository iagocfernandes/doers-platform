"""Bounded protocol to the private Hermes command broker. No shell or user paths."""
import json
import re
import socket
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from backend.hermes import SourceError

MAX_MESSAGE = 2 * 1024 * 1024
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z")

def validate_change(body):
    if not isinstance(body, dict) or set(body) - {'enabled', 'name', 'schedule', 'revision', 'idempotency_key'}:
        raise ValueError('invalid_fields')
    if not re.fullmatch(r'[a-f0-9]{64}', body.get('revision', '') if isinstance(body.get('revision'), str) else ''):
        raise ValueError('revision_required')
    if str(UUID(body.get('idempotency_key', ''))) != body['idempotency_key']:
        raise ValueError('idempotency_required')
    if not set(body).intersection({'enabled', 'name', 'schedule'}):
        raise ValueError('change_required')
    if 'enabled' in body and set(body).intersection({'name', 'schedule'}):
        raise ValueError('separate_lifecycle_change')
    if 'enabled' in body and type(body['enabled']) is not bool:
        raise ValueError('invalid_enabled')
    if 'name' in body and (not isinstance(body['name'], str) or not 1 <= len(body['name'].strip()) <= 160 or
                           any(ord(c) < 32 for c in body['name'])):
        raise ValueError('invalid_name')
    if 'schedule' in body:
        value = body['schedule']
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
    return body

class OperationClient:
    operation_timeouts = {}

    def __init__(self, socket_path):
        self.socket_path = str(socket_path)

    def request(self, operation, organization_id, agent_id, **kwargs):
        payload = dict(operation=operation, organization_id=organization_id, agent_id=agent_id, **kwargs)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(self.operation_timeouts.get(operation, 12))
                stream.connect(self.socket_path)
                stream.sendall(json.dumps(payload, separators=(',', ':')).encode() + b'\n')
                chunks = bytearray()
                while b'\n' not in chunks and len(chunks) <= MAX_MESSAGE:
                    chunk = stream.recv(min(65536, MAX_MESSAGE + 1 - len(chunks)))
                    if not chunk:
                        break
                    chunks.extend(chunk)
                if len(chunks) > MAX_MESSAGE or not chunks.endswith(b'\n'):
                    raise ValueError('Invalid response')
                result = json.loads(chunks)
            if result.get('error'):
                error = result['error']
                raise BrokerError(error.get('code', 'broker_unavailable'), error.get('status', 503))
            if not isinstance(result.get('data'), dict):
                raise ValueError('Invalid response')
            return result['data']
        except BrokerError:
            raise
        except (OSError, ValueError, TypeError):
            raise BrokerError('broker_unavailable', 503) from None

class BrokerError(SourceError):
    def __init__(self, code, status=503):
        self.status = status
        super().__init__(code, {
            'profile_revision_conflict': 'Este agente mudou. Atualize os dados antes de salvar.',
            'profiles_not_configured': 'A personalização deste espaço ainda não está disponível.',
            'profile_limit': 'O escritório comporta dez agentes visíveis. Oculte um agente antes de criar outro.',
            'profile_not_primary': 'O agente principal mudou. Abra a lateral do agente atual para continuar.',
            'profile_unavailable': 'O Hermes ainda não confirmou este perfil. Atualize e tente novamente.',
            'integration_authorization_required': 'Esta integração precisa de uma autorização própria antes de ser importada.',
            'integration_policy_unsupported': 'O Hermes não confirmou a restrição de ferramentas. A alteração não foi aplicada.',
            'profile_policy_unsupported': 'O Hermes não confirmou a restrição de ferramentas. A alteração não foi aplicada.',
            'stale_revision': 'Este item mudou. Atualize os dados antes de salvar.',
            'memory_ambiguous': 'A memória contém entradas duplicadas. A edição foi bloqueada para preservar as informações existentes.',
            'memory_format': 'A formatação desta memória requer revisão no Hermes antes da edição pela Doers.',
            'memory_rejected': 'O Hermes recusou a alteração. Revise o texto e o limite de memória.',
            'memory_sensitive': 'Esta memória contém informação de acesso e não pode ser editada pelo painel.',
            'memory_unavailable': 'A memória deste agente está temporariamente indisponível.',
            'idempotency_conflict': 'Esta solicitação já foi usada para outra alteração.',
            'pending_command': 'A alteração anterior precisa de conferência antes de uma nova tentativa.',
            'invalid_change': 'Confira os dados informados.',
            'routine_terminal': 'Esta rotina foi concluída e não pode ser reativada.',
            'profile_archived': 'Esta conversa pertence a um agente arquivado. Abra uma nova conversa com o Steve.',
            'not_found': 'Este recurso não está disponível para sua conta.',
            'broker_unavailable': 'O controle deste agente está temporariamente indisponível.',
            'computer_unavailable': 'O computador do Steve está indisponível agora.',
            'computer_control_busy': 'Outra pessoa está controlando o computador do Steve.',
            'computer_control_lost': 'O controle desta janela expirou ou mudou. Assuma novamente.',
            'computer_access_required': 'Sua conta precisa de acesso de operação para ver esta tela.',
            'session_required': 'Entre na sua conta para acessar a plataforma.',
            'session_invalid': 'Sua sessão expirou ou não é válida. Entre novamente.',
            'lock_unavailable': 'O agente está atualizando as rotinas. Tente novamente.',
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
            'office_result_stale': 'O resultado da reunião mudou. Atualize antes de marcar como revisado.',
            'office_round_stale': 'A rodada da reunião mudou ou ainda está em execução. Atualize antes de encerrar.',
            'office_limit': 'O Office atingiu o limite de conversas ou execuções simultâneas.',
            'office_approval_stale': 'Esta aprovação mudou. Atualize a conversa antes de responder.',
            'work_block_not_found': 'O bloco mudou ou não existe nesta página. Atualize a tarefa antes de editar.',
            'work_revision_conflict': 'Este trabalho mudou. Confira a versão atual antes de salvar.',
            'workspace_page_attachments_unsupported': 'O envio de arquivos está disponível nas páginas de tarefas.',
            'workspace_access_conflict': 'As permissões deste item são incompatíveis com a ação solicitada.',
            'workspace_access_read_only': 'Seu acesso a este item permite apenas consulta.',
            'workspace_access_members_invalid': 'Confira os membros e seus papéis nas permissões deste item.',
            'workspace_database_schema_conflict': 'A coluna ainda é usada em registros ou visualizações. Confira os usos antes de alterar a estrutura.',
            'work_outcome_required': 'Registre a entrega ou vincule um resultado antes de concluir.',
            'work_limit': 'O espaço de trabalho chegou ao limite. Fale com a Doers para ampliar.',
            'office_work_limit': 'O espaço de trabalho chegou ao limite. Fale com a Doers para ampliar.',
            'work_delivery_stale': 'Esta entrega não é mais a versão atual disponível para aprovação. Atualize a tarefa.',
            'work_delivery_required': 'Esta tarefa ainda não tem uma entrega para revisar.',
            'work_mention_unavailable': 'Esta pessoa ou agente não está disponível nesta organização. Atualize a lista de menções.',
            'review_reviewer_unavailable': 'Escolha um responsável ativo que possa revisar nesta organização.',
            'review_submitter_required': 'Somente quem enviou esta peça pode publicar uma nova versão.',
            'review_reviewer_required': 'Somente a pessoa designada pode decidir esta revisão.',
            'review_piece_required': 'Esta execução não produziu uma peça pública para revisar.',
            'review_revision_conflict': 'A revisão mudou. Atualize o item antes de continuar.',
            'review_state_conflict': 'Esta ação não corresponde mais ao estado atual da revisão.',
            'office_review_limit': 'O espaço atingiu o limite de revisões. Fale com a Doers para ampliar.',
            'office_channel_limit': 'Este canal atingiu o limite de mensagens. Fale com a Doers para ampliar.',
            'work_mention_required': 'Inclua a menção explícita ao agente selecionado no comentário.',
            'work_execution_active': 'Esta tarefa tem uma execução ativa. Cancele a execução antes de alterar as instruções ou o responsável.',
            'work_execution_terminal': 'A execução já terminou ou a tarefa foi encerrada. Atualize os dados antes de continuar.',
            'work_execution_profile_required': 'Escolha um agente responsável antes de executar ou agendar esta tarefa.',
            'work_execution_output_missing': 'O agente terminou sem registrar uma entrega. Confira a conversa da execução.',
        }.get(code, 'Não foi possível concluir esta alteração.'))
