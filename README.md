# Daimon OS

Daimon OS é um projeto open source para um sistema operacional agent-first. A visão é oferecer um ambiente Linux mínimo e imutável cuja interface principal fica fora do Chromium. Nesta etapa, a shell React recebe uma casca Tauri 2 para Windows e continua conectada a um orquestrador Python local.

## Estado atual

A interface conversa com o orquestrador local para saúde, triagem, estimativas, planejamento, execução governada, orçamento, aprovações, memórias, skills e eventos de auditoria. Jev/TypeSafe e OpenRouter podem ser configurados pelo usuário. Sem credenciais, os fluxos usam fallback simulado. Memórias não são anexadas automaticamente aos pedidos aos provedores. Tarefas do plano podem declarar chamadas tipadas de skills instaladas. A execução é explícita pela shell, passa pelo broker e pausa para aprovações necessárias.

A configuração Tauri e o ciclo do sidecar Python estão implementados. O sidecar é iniciado pelo app quando não há um orquestrador saudável na porta local 8000. Ao fechar, o app encerra somente o processo filho que iniciou. O build nativo ainda exige a toolchain Windows descrita abaixo.

A fundação da imagem live Linux foi acrescentada em `os/`. Ela define Debian 13 Trixie, uma sessão de aplicação única Cage/Tauri, o sidecar Python, setup de chaves no primeiro boot e volume de dados separado. Ainda não há ISO validado nem prova em VM nesta revisão. Nenhum dispositivo foi gravado.

## Pré-requisitos

- Node.js 20 ou superior e npm.
- Python 3.11 ou superior com pip para empacotar o sidecar.
- Rust estável para o alvo `x86_64-pc-windows-msvc`.
- Microsoft C++ Build Tools com o workload Desktop development with C++.
- Microsoft Edge WebView2 Runtime.
- A primeira geração do sidecar baixa PyInstaller para a pasta ignorada do projeto. Os comandos do app apontam caches e artefatos de compilação para `E:\daimon-os`.

Em Windows, `npm run app:dev` e `npm run app:build` usam `CARGO_HOME` e `RUSTUP_HOME` dentro de `.cache` no pendrive e acrescentam `CARGO_HOME\bin` ao PATH do processo. Instale Rustup com os mesmos caminhos antes de usar os comandos. Exemplo para o PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path 'E:\daimon-os\.tmp','E:\daimon-os\.cache' | Out-Null; $env:RUSTUP_HOME='E:\daimon-os\.cache\rustup'; $env:CARGO_HOME='E:\daimon-os\.cache\cargo'; Invoke-WebRequest -Uri 'https://win.rustup.rs/x86_64' -OutFile 'E:\daimon-os\.tmp\rustup-init.exe'; & 'E:\daimon-os\.tmp\rustup-init.exe' -y --default-host x86_64-pc-windows-msvc --default-toolchain stable; $env:PATH="$env:CARGO_HOME\bin;$env:PATH"; rustup show
```

O instalador do Microsoft C++ Build Tools é separado. Os comandos abaixo não instalam nem atualizam componentes automaticamente.

## Comandos de uma linha

Na raiz do repositório, `npm install` prepara dependências da shell e do CLI Tauri.

```powershell
npm run app:dev
```

Prepara o sidecar Python em `apps/shell/src-tauri/binaries`, inicia o Vite e abre a casca Tauri. O sidecar é empacotado em modo sem console. O PyInstaller one-file usa uma pasta temporária do sistema durante a execução e a remove ao sair. Essa extração temporária pode ocorrer no volume definido por `%TEMP%` ou `%TMP%` e não é uma instalação permanente.

```powershell
npm run app:build
```

Gera a shell web, o executável sidecar e os instaladores Windows disponíveis para a toolchain configurada. Os arquivos de saída ficam sob `apps/shell/src-tauri/target`.

```powershell
npm run verify
```

Roda testes Python mockados, validação da configuração e dos ícones Tauri, typecheck, lint e build web. Não chama provedores externos.

## Dados e credenciais

No navegador e no servidor de desenvolvimento, o banco padrão é `data/daimon.sqlite3` e o arquivo `.env` fica na raiz do repositório. `DAIMON_DATA_DIR` pode apontar para outro diretório dentro do repositório.

No `app:dev` Tauri, o banco e `.env` continuam em `data/` e na raiz do repositório, como no servidor de desenvolvimento atual. No app empacotado, o Rust resolve a pasta de dados do usuário com `app_data_dir` do Tauri. É possível definir um caminho absoluto alternativo pela variável de processo `DAIMON_DESKTOP_DATA_DIR`. O processo local usa o caminho selecionado para `daimon.sqlite3` e procura `.env` no mesmo diretório. O app não inclui nem cria o arquivo `.env`. Nenhum recurso de dados é listado no bundle. O diretório não é criptografado, então proteja o dispositivo e o volume que o contém.

O cliente React não recebe chaves. Elas são lidas exclusivamente pelo processo Python local. Se forem configuradas, objetivos e triagens podem ser enviados ao serviço de provedor correspondente. Avalie a política de privacidade antes de enviar conteúdo sensível.

Na imagem Linux proposta, o setup pergunta separadamente “API do System One” e “API do System Two” com entrada oculta. Valores vazios mantêm o modo simulado e não iniciam teste de rede. Chaves e SQLite ficam em `/home/daimon/.local/share/com.daimon.os`, montado de `DAIMON_DATA`, fora do sistema live. A interface do assistente usa Tauri/Cage, e Chromium não é aberto na inicialização. Detalhes, limitações, comandos e layout de partição ainda não autorizado estão em [`os/README.md`](os/README.md).

## Skills e ferramentas

Os manifestos declarativos ficam em `skills/<nome>/skill.json`. Cada manifesto declara comandos, parâmetros tipados, permissões (`read_files`, `write_files`, `network` ou `process`), risco, limites e aprovação. O orquestrador valida os manifestos ao iniciar. Um manifesto inválido aparece no painel de Skills e seus comandos não ficam disponíveis.

O broker local é o único caminho para executar comandos. A política `DAIMON_TOOL_PERMISSIONS` lista permissões disponíveis e, por padrão, concede somente `read_files`. Risco alto, permissão ausente ou `requiresApproval` cria um pedido em Aprovações. Uma aprovação autoriza um comando uma vez. O broker verifica novamente o manifesto aprovado antes de executar e registra solicitação, decisão, execução ou erro na linha do tempo. Os resumos de auditoria omitem conteúdo de arquivo e parâmetros de URL depois de `?` ou `#`.

A skill de arquivos lista e lê texto UTF-8 na pasta `workspace` ao lado do banco local, limitada a 64 KiB por leitura. Escrever arquivos tem limite de 32 KiB e exige aprovação para cada gravação. Caminhos absolutos, `..`, links, junctions e nomes conhecidos de arquivos de credenciais são recusados. O app empacotado guarda `workspace` na pasta de dados do usuário, fora do repositório e do instalador. `DAIMON_WORKSPACE_DIR` permite escolher outro diretório local.

A skill de navegação faz somente GET em HTTP ou HTTPS, exige aprovação e verifica que o destino resolve para IP público. Redirecionamentos são revalidados e a conexão usa o endereço validado. Ela não envia cookies, credenciais nem formulários e aceita apenas HTML ou texto simples, com até 1 MiB e três redirecionamentos. A navegação autenticada, Chromium/CDP e computer use ainda não existem. O processamento de um plano começa somente por ação explícita na shell. Os testes usam respostas de fixture e não acessam a rede.

O painel Skills permite escolher um comando e informar parâmetros manualmente. Escrita e navegação aparecem primeiro como pedidos pendentes em Aprovações; após a decisão, o resultado fica visível no painel Skills. O broker não anexa memória a comandos nem envia conteúdo aos provedores.

## Execução de planos

O System Two recebe a lista de skills instaladas e pode anexar a uma tarefa uma chamada tipada com skill, comando e parâmetros. Antes de salvar o plano, o orquestrador confirma que a skill e o comando estão no manifesto local e valida os parâmetros declarados. A shell inicia o processamento explicitamente. O executor percorre as tarefas na ordem e chama ferramentas somente pelo broker. Tarefas sem skill aparecem como manuais e não são apresentadas como trabalho concluído.

Pedidos de aprovação pausam a sequência. Aprovar libera a chamada uma vez e retoma a próxima tarefa; recusar ou ocorrer erro interrompe o plano naquele ponto. Resultados resumidos, estado, ator e referências da linha do tempo são persistidos por tarefa. Após reinício, resultados concluídos não são executados novamente. Uma tarefa que estava em execução vira falha de resultado incerto e também não é repetida automaticamente.

Os limites padrão são quatro tarefas com skill por plano e oito chamadas de ferramenta por objetivo. Eles podem ser ajustados no ambiente local com `DAIMON_MAX_EXECUTABLE_TASKS_PER_PLAN` e `DAIMON_MAX_TOOL_CALLS_PER_OBJECTIVE`. O painel Tarefas mostra andamento, pausas, limites e evidências. Falha ou recusa exige revisão antes de qualquer nova tentativa manual.

## Caixa de entrada

A página Caixa de entrada recebe mensagens coladas manualmente ou arquivos `.txt`, `.md` e `.eml` UTF-8 da pasta local configurada. O orquestrador verifica a pasta a cada cinco segundos, aceita arquivos de 1 a 64 KiB, deduplica por SHA-256 e preserva cada original. `DAIMON_INBOX_DIR` escolhe a pasta; sem essa variável, ela fica em `<DAIMON_DATA_DIR>/inbox`.

System One classifica cada item como urgente, importante ou ruído, estima um tipo e salva evidência e próximo passo. Confiança abaixo de 72%, erro do provedor ou fallback sem confiança calibrada exige decisão humana. Ruído apenas perde prioridade. Nada é apagado automaticamente, nenhuma conta é conectada e nenhuma resposta é enviada.

Quando uma chave System One estiver configurada, a triagem recebe assunto, remetente e até 6.000 caracteres do corpo. Memórias não são anexadas. O fallback local é demonstrativo. Transformar um item em objetivo envia um recorte de até 600 caracteres ao fluxo existente de objetivo e orçamento. Isso pode chamar os provedores configurados conforme os limites existentes. O botão é manual e não envia resposta ao remetente.

## Interface web e orquestrador

Requisitos para desenvolvimento web são Node.js 20 ou superior, npm e Python 3.11 ou superior. Instale as dependências com `npm install` e prepare o ambiente padrão do projeto:

```powershell
python -m venv --without-pip services/orchestrator/.venv
```

Para executar somente o serviço Python:

```powershell
services/orchestrator/.venv/Scripts/python.exe services/orchestrator/server.py
```

O servidor escuta em `http://127.0.0.1:8000`. No modo navegador, a shell Vite fica em `http://127.0.0.1:5173`. O modo desktop usa a origem Tauri e permite apenas a API local indicada na CSP.

## Estrutura

- `apps/shell` contém a interface React, a API de frontend e os scripts de build Tauri e sidecar.
- `apps/shell/src-tauri` contém Rust, configurações, capacidade mínima e a marca usada nos ícones.
- `packages/protocol` define os contratos compartilhados entre a shell e a API.
- `services/orchestrator` contém o servidor Python, adaptadores, SQLite e testes mockados.
- `docs` registra a arquitetura e o roadmap.

## Licença

Este projeto é distribuído sob a licença MIT. Consulte [`LICENSE`](LICENSE).
