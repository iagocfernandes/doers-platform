# Doers para Mac · teste local 0.1.1

A versão 0.1.1 permite os links de autorização guiada em
`https://connect.composio.dev/link/IDENTIFICADOR`. Eles abrem no navegador padrão;
o consentimento continua fora do WebKit do app. Host, HTTPS, porta, credenciais na
URL, caminho e fragmento são validados antes da abertura. Outros endereços Composio
não entram na lista de permissão. Feche com `⌘Q` e reabra após atualizar o aplicativo.

Cliente Tauri 2 para abrir `https://doers.srv1954243.hstgr.cloud/#office` no WebKit do macOS. Usa a plataforma publicada e sua autenticação existente. Não inicia servidor, não copia credenciais de outros aplicativos e não altera o backend.

## Compilar

Pré-requisitos: Mac Apple Silicon, Command Line Tools, Rust estável ≥ 1.90 e Node/npm. A saída atual exige macOS 12 ou mais recente. O primeiro build baixa dependências Rust e pode levar vários minutos.

```sh
cd /Users/iagoamorim/Projects/doers/30_operations/doers-work-manager/desktop
npm ci
npm test
npm run build
node ../scripts/package-mac.mjs --copy-downloads
```

O app sai em `src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Doers.app`. O comando produz apenas `.app`; o empacotador do projeto cria o DMG sem automação do Finder. `npm run dev` abre a mesma plataforma publicada; não usa um backend de desenvolvimento.

Dependências diretas fixadas após consultar os registros em 14/11/2026: Tauri `2.12.5`, tauri-build `2.7.4`, tauri-plugin-opener `2.7.3` e CLI npm `2.12.4`. São versões diferentes do mesmo ecossistema 2.x. Tauri 3 alpha foi excluído. `Cargo.lock` e `package-lock.json` fixam dependências transitivas após a primeira resolução.

## Comportamento

- `⌘1`: escritório. `⌘R`: recarregar. `⌘[` / `⌘]`: histórico. `⌘⇧B`: abrir no navegador. O menu Editar fornece copiar/colar/desfazer; Janela fornece minimizar, zoom e tela cheia.
- Fechar a janela preserva o processo e a sessão. Clicar no Dock reabre a janela. `⌘Q` encerra o processo. A sessão WebKit é separada da sessão do navegador.
- Links permitidos fora da plataforma abrem no navegador padrão. Links internos permanecem na mesma origem HTTPS. Não há importação automática da sessão do navegador nem integração de retorno por deep link. O login por senha do painel acontece dentro do app; o device code do ChatGPT acontece no navegador.
- O microfone tem descrição de privacidade e entitlement de áudio. O app solicita a decisão padrão do WebKit para microfone na origem Doers; câmera, captura de tela e demais tipos de permissão são recusados quando o backend os oferece. O usuário ainda precisa autorizar o macOS/WebKit e iniciar a gravação.
- A plataforma exige internet. Se a primeira navegação falhar, use `Escritório → Ajuda de conexão` ou `⌘R`. A ajuda é um arquivo local disponível mesmo sem conexão. Não há trabalho offline, atualização automática ou notificações nativas nesta versão.

## Fronteira de segurança

O webview principal permite apenas o esquema HTTPS, host exato da plataforma e porta 443, sem usuário/senha na URL. A lista de hosts externos está em `src-tauri/src/policy.rs`: não usa comparação por sufixo. Links `file:`, `javascript:`, protocolos de apps e hosts desconhecidos são bloqueados.

Nenhuma capability é concedida. Não há comandos Rust registrados, plugins inicializados, API global Tauri, permissões remotas de IPC, shell, leitura arbitrária de arquivos ou servidor local. O crate opener é usado apenas pela função Rust que valida a URL antes de chamar o navegador. O CSP local restringe a página de ajuda; o servidor continua controlando o CSP da plataforma remota.

Downloads passam pela política da origem, incluindo blobs gerados por essa origem. São salvos em Downloads, com nome sanitizado e destino reservado para evitar colisões entre arquivos existentes e downloads simultâneos. O backend WebKit desta versão não oferece uma caixa de salvar nesse callback; o app não abre nem executa o arquivo salvo. Uploads usam o seletor de arquivos do WebKit.

## Validação obrigatória no app instalado

1. Abrir o app, entrar com a própria conta, selecionar Steve e verificar que o escritório publicado carrega. Recarregar e reabrir pelo Dock; sair da conta e confirmar que o acesso é encerrado.
2. Enviar uma mensagem de teste deliberada. Gravar áudio, conferir o pedido de microfone, cancelar uma gravação e negar permissão para conferir o erro da interface. O teste de envio usa o serviço real e pode consumir a assinatura/API configurada.
3. Abrir a autorização ChatGPT pelo device code e conferir que abre no navegador. O consentimento real e a vinculação continuam sendo ações do titular.
4. Baixar um arquivo e encontrá-lo em Downloads. Testar link externo permitido (OpenAI, OpenRouter, Google Docs/Drive, Notion, GitHub ou autorização Composio), link bloqueado (o título informa o bloqueio), copiar/colar, atalhos, redimensionar e fechar/reabrir.
5. Desligar a conexão antes de abrir, usar a ajuda de conexão, restaurar a rede e tentar novamente. A falta de internet não deve ser confundida com sessão expirada.

Os seis testes Rust de política cobrem origem, porta, userinfo, protocolos perigosos, hosts parecidos, links de consentimento Composio, blobs, nomes de arquivo e downloads simultâneos. Eles não comprovam comportamento de WebKit, login real, gravação, seletor de arquivos ou instalação. Não existe automação nativa autorizada neste ambiente; nenhuma validação de UI deve ser presumida a partir do build.

## Distribuição

Este build usa assinatura ad hoc (`-`) para teste local. Não possui identidade Developer ID nem notarização Apple. A assinatura ad hoc não é uma autorização da Apple. O Gatekeeper pode exigir `Ajustes do Sistema → Privacidade e Segurança → Abrir Mesmo Assim` para uma cópia baixada; não desative o Gatekeeper globalmente. Uma distribuição pública exige assinatura e notarização próprias.

Fontes: [pré-requisitos oficiais](https://v2.tauri.app/start/prerequisites/), [configuração](https://v2.tauri.app/reference/config/), [menus](https://v2.tauri.app/learn/window-menu/), [WebviewWindowBuilder](https://docs.rs/tauri/latest/tauri/webview/struct.WebviewWindowBuilder.html) e [opener](https://v2.tauri.app/plugin/opener/).
