# Padrão WhatsApp por organização

O bootstrap de um tenant novo prepara modo `bot`, DMs com `pairing`, grupos desativados, menção obrigatória, observação de grupos desativada e encaminhamento de mensagens do owner desativado. Nenhuma identidade, allowlist, sessão, credencial, histórico ou instrução pessoal do Steve é copiada. O canal continua desativado até a conexão autorizada.

O adapter nativo escolhe modo por `WHATSAPP_MODE`, não pelo YAML. O bootstrap grava `bot` em `config/runtime.env` e no `.env` do home próprio antes do primeiro start. Mantenha esses dois arquivos coerentes quando um operador escolher `bot` ou `self-chat`. O broker resolve primeiro o ambiente privado efetivo pelo getter nativo; uma declaração YAML é fallback apenas do broker e não reconfigura o gateway. Valores diferentes devem ser reconciliados pelo operador antes da ativação.

O broker só preenche defaults ausentes e preserva escolhas privadas existentes, inclusive allowlists, policies e `self-chat` explícito. Modo inválido é recusado antes de iniciar o bridge. Alterar tenants existentes exige o procedimento operacional de recarga protegida; nunca reaplicar o bootstrap. Provider, modelo e autenticação de IA existentes são preservados.

`AGENTS.md` e `skills/i-have-adhd/SKILL.md` já integram o bootstrap: o estilo é permanente para plataforma e WhatsApp, com opção individual de sair. A presença dos arquivos não comprova execução; valide comportamento por canal após a ativação.
