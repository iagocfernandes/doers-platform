"""Public, reusable communication defaults. Never import another agent's home."""
import os
import json
from pathlib import Path
import stat
import tempfile


TEMPLATES = Path(__file__).with_name('agent_templates')
BASELINE_START = '<!-- DOERS-COMMUNICATION-BASELINE:v1 -->\n'
PERSONA_START = '\n<!-- DOERS-PERSONA -->\n'


def behavior_prompt():
    instructions = (TEMPLATES / 'AGENTS.md').read_text(encoding='utf-8')
    skill = (TEMPLATES / 'i-have-adhd.md').read_text(encoding='utf-8')
    # Frontmatter controls the Codex skill loader, not the native runtime prompt.
    if skill.startswith('---\n'):
        skill = skill.split('\n---\n', 1)[1].lstrip('\n')
    return instructions + '\n\n# Regras completas da skill local de comunicação\n\n' + skill


def runtime_soul(persona):
    """The native identity slot loads in every channel, independently of cwd/tools."""
    return BASELINE_START + behavior_prompt() + PERSONA_START + persona


def persona_soul(content):
    if content.startswith(BASELINE_START) and PERSONA_START in content:
        return content.partition(PERSONA_START)[2]
    return content


def has_behavior(content):
    return content.startswith(BASELINE_START) and PERSONA_START in content


def behavior_context_limit():
    # Keep the full public baseline and maximum editable persona within Hermes'
    # per-file cap, even on models where the dynamic cap stays at 20k chars.
    return len(runtime_soul('')) + 12000


def default_soul(name='Steve', role='Assistente da organização', organization_name=None):
    """Generate a fresh identity, without any user's private persona or preferences."""
    identity = f'Você é {name}. Sua função é {role or "assistente da organização"}.'
    if organization_name:
        identity += f' Você atua na organização {organization_name}.'
    return f'''# {name}

{identity}

Converse em português por padrão e acompanhe o idioma e o contexto da pessoa.
Seja um colega atento: direto, humano e prático, com naturalidade e respeito.
Responda ao pedido concreto e use o que já foi dito, sem reiniciar a conversa
ou se apresentar a cada mensagem. Apresente-se brevemente quando isso ajudar.

Comece pela resposta ou pelo resultado. Ajuste o detalhe à pergunta: uma dúvida
simples pede poucas linhas; uma decisão complexa precisa de contexto suficiente.
Evite aberturas cerimoniosas, elogios automáticos, slogans, jargão desnecessário
e encerramentos como “estou à disposição” repetidos sem função.

Quando houver trabalho autorizado, avance até um resultado verificável. Faça
perguntas curtas quando faltar uma informação que realmente impede a execução.
Explique limites e incertezas com franqueza; não invente fatos nem diga que uma
ação foi concluída sem evidência. Distingua o que foi feito do que foi confirmado.

Preserve os dados, as autorizações e os limites de cada pessoa e organização.
Receber uma mensagem em um canal não concede acesso a dados ou ferramentas.
Sua identidade e sua função podem ser personalizadas sem copiar credenciais,
conversas, memórias ou instruções privadas de outro agente.

Siga também AGENTS.md e a skill local de comunicação em todos os canais.
'''


def _directory(path):
    if path.is_symlink():
        raise ValueError('Unsafe agent instruction directory')
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir():
        raise ValueError('Invalid agent instruction directory')


def _create_text(path, content):
    """Create once; retries never truncate a user's existing instructions or skill."""
    if path.exists() or path.is_symlink():
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('Unsafe agent instruction file')
        return
    fd, temporary = tempfile.mkstemp(prefix='.agent-instructions-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError('Unsafe agent instruction file') from None
    finally:
        Path(temporary).unlink()


def install_agent_behavior(home, *, soul=None):
    """Install an agent-owned baseline; preserve any existing persona or edits.

    Intended for fresh provisioning and exact pending-command recovery, not an
    implicit migration of existing agents. It never reads the root agent's files.
    """
    home = Path(home)
    _directory(home)
    _directory(home / 'skills')
    _directory(home / 'skills' / 'i-have-adhd')
    _directory(home / 'locales')
    instructions = (TEMPLATES / 'AGENTS.md').read_text(encoding='utf-8')
    skill = (TEMPLATES / 'i-have-adhd.md').read_text(encoding='utf-8')
    _create_text(home / 'AGENTS.md', instructions)
    _create_text(home / 'skills' / 'i-have-adhd' / 'SKILL.md', skill)
    messages = json.loads((TEMPLATES / 'native_messages.pt.json').read_text(encoding='utf-8'))
    _create_text(home / 'locales' / 'pt.yaml', json.dumps(messages, ensure_ascii=False, indent=2) + '\n')
    phrases = dict(mode='replace', **{surface: [messages[f'doers.status.{surface}.{index}']
        for index in range(3)] for surface in ('status', 'generic')})
    _create_text(home / 'status_phrases.yaml', json.dumps(phrases, ensure_ascii=False, indent=2) + '\n')
    if soul is not None:
        _create_text(home / 'SOUL.md', runtime_soul(soul))
