# Arquitetura do Daimon OS

## Decisões cravadas

- A visão é um sistema operacional agent-first, com Linux mínimo e imutável.
- A interface do assistente é a tela principal fora do Chromium. O Chromium será uma ferramenta de navegação dos agentes, sem funcionar como ambiente principal de trabalho.
- Skills ocupam o lugar de programas tradicionais. Vários assistentes devem compartilhar estado em um ambiente com permissões governadas.
- A interface usa React, TypeScript, Tailwind CSS, Zustand e componentes no estilo shadcn/ui. A casca Windows usa Tauri 2 e a mesma shell React.
- O orquestrador é em Python. MCP integra ferramentas e dados verticalmente. A2A coordena agentes horizontalmente.
- System One classifica tipo, dificuldade, risco e modalidade, recomenda capacidade suficiente e dimensiona a formação de agentes. Regras determinísticas permanecem em código. Baixa confiança deve escalar para System Two ou para o Giovani.
- System Two prepara raciocínio e planos com agentes por meio de um provedor selecionado.
- O instalador futuro deve pedir credenciais por papel, identificadas como “API System One” e “API System Two”. Esta etapa não coleta nem armazena chaves.
- A identidade visual usa cinzas quentes e âmbar, texto branco quente, tipografia sem serifa e uma presença visual do assistente que muda conforme o estado.
- Agentes recebem permissões delimitadas, sem credenciais brutas. Ações sensíveis passam por aprovação e devem ser auditáveis e reversíveis quando possível. Conteúdo de páginas, arquivos e outros agentes é dado, não ordem automática.
- A licença do repositório é MIT.

## Implementação atual

- `apps/shell` chama somente o servidor local de `services/orchestrator` para saúde, triagem, planejamento, objetivos, memórias e linha do tempo. Nenhuma chave é compilada no cliente.
- O adaptador System One usa TypeSafe/Jev por `POST https://api.typesafe.ai/v1/systemone`, com perguntas `noul` para categoria, dificuldade e risco.
- O adaptador System Two usa OpenRouter chat completions com o modelo definido em `SYSTEM_TWO_MODEL`, solicita JSON e valida resumo, tarefas, responsáveis e próximos passos antes de responder.
- O fluxo usa servidor e cliente HTTP da biblioteca padrão, com timeout curto, sem retry, sem logs de chave ou corpo upstream, e sem execução de ferramenta. Erros do provedor não devolvem a resposta bruta à shell.
- Sem chave/configuração, cada etapa usa fallback local identificado por `simulated: true`. A configuração pode estar parcial, então uma etapa pode ser real e a outra simulada.
- Chaves residem no `.env` ignorado na raiz e só são lidas pelo processo Python. Quando configurado, o objetivo pode ser enviado a serviços externos. Não submeta conteúdo sensível sem avaliar as políticas desses provedores.
- Probabilidades `noul` são expostas quando fornecidas pelo TypeSafe. O campo de confiança usa o maior escore de categoria selecionado e não é uma medida de segurança calibrada. Créditos TypeSafe não são apresentados como dólares.
- O orçamento local persiste um limite padrão por objetivo, um limite diário UTC e limites específicos por objetivo. Antes do System Two, a API grava uma estimativa baseada em tarifas configuradas por 1.000 tokens, aproximadamente um token por quatro caracteres de prompt e até 500 tokens de saída. Sem tarifa real configurada, o custo fica desconhecido e exige aprovação. Fallback simulado exibe estimativa de US$ 0 porque não chama um provedor.
- O custo real em USD é registrado depois da resposta quando informado. Créditos e unidades próprias dos provedores são auditados e exibidos separadamente, sem conversão presumida. Execuções em andamento reservam a estimativa no orçamento. Limites e aprovações são editáveis pela shell e persistidos no SQLite.
- Pedidos de aprovação são vinculados ao objetivo e ação, expiram em 24 horas e registram solicitante, decisão, horário e justificativa. Aprovar libera uma geração de plano do pedido. A geração não executa ferramentas externas.
- Os contratos compartilhados entre a shell e a API estão descritos em `packages/protocol` e validados pelo servidor Python.
- SQLite local guarda memórias tipadas, objetivos, triagens, planos e eventos. O caminho padrão é `data/daimon.sqlite3`, configurável com `DAIMON_DATA_DIR` dentro da raiz do repositório. Arquivos de banco e WAL estão ignorados pelo Git.
- `GET /memories`, `POST /memories`, `PUT /memories/{id}` e `DELETE /memories/{id}` oferecem CRUD local. A shell exige confirmação explícita antes de apagar. Os registros não são incluídos automaticamente em solicitações aos provedores.
- `GET /objectives` e `GET /objectives/{id}` expõem objetivos e os resultados persistidos. `/budget`, `/objectives/{id}/budget` e `/approvals` sustentam os painéis reais de limites e decisões. `GET /timeline` fornece eventos imutáveis e paginados para objetivo recebido, triagem, estimativa, aprovação, plano, erro de provedor e alterações de orçamento ou memória.
- Skills são manifestos declarativos em `skills/<nome>/skill.json`. O validador rejeita formato, tipo, risco, permissão e limites desconhecidos, e a skill inválida não é registrada. O sidecar PyInstaller inclui os manifestos como dados locais; nenhuma dependência de skill é instalada fora do projeto.
- `GET /skills` lista comandos declarados, parâmetros tipados, permissões, risco e erros de manifesto. `POST /tools/execute` é a entrada manual da shell para o broker. Nenhum agente tem acesso a filesystem, rede ou processo sem passar por esse broker.
- A política `DAIMON_TOOL_PERMISSIONS` aceita `read_files`, `write_files`, `network` e `process`, e concede somente `read_files` por padrão. `requiresApproval`, risco alto e qualquer permissão não concedida abrem um pedido `external_action` na central existente. A aprovação registra uma liberação de uso único; o status pendente é consumido transacionalmente e o broker confirma que o hash, as permissões e o risco do manifesto não mudaram antes de executar.
- Eventos de ferramenta registram ator, skill, comando, resumo redigido de parâmetros e resultado. Conteúdo escrito/lido não entra no evento. URLs têm query e fragmento omitidos. Aprovação, recusa, expiração, execução e falha são eventos append-only.
- `local-files` usa a pasta configurada em `DAIMON_WORKSPACE_DIR` ou, por padrão, `<DAIMON_DATA_DIR>/workspace`. A leitura aceita apenas texto UTF-8 até 64 KiB; escrita manual aceita até 32 KiB e requer aprovação. O resolvedor rejeita caminhos absolutos, traversal, symlinks e junctions. Arquivos com nomes de credenciais conhecidos não podem ser lidos ou escritos. No app empacotado, o diretório de dados e workspace ficam fora do bundle.
- `public-web` usa `http.client`, `urllib.parse`, `socket` e `html.parser` da biblioteca padrão. Faz GET sem cookies, autenticação ou formulário, rejeita protocolos fora de HTTP/HTTPS e endereços não públicos, conecta ao IP público validado e revalida até três redirecionamentos. Limites são 8 segundos e 1 MiB, somente para `text/html` ou `text/plain`. O comando exige aprovação de uso único. Testes usam um fetcher mockado.
- As migrações SQLite usam `PRAGMA user_version` e a tabela `schema_migrations`. O banco é local e não criptografado. Proteja o dispositivo e o volume que o contém.
- `apps/shell/src-tauri` restringe a capacidade à janela principal, APIs core e um spawn sem argumentos para o executável sidecar do orquestrador. A API JavaScript não recebe shell genérico, acesso amplo ao sistema de arquivos ou cliente HTTP de Tauri.
- A CSP de produção permite os canais IPC do Tauri e `http://127.0.0.1:8000`. A CSP de desenvolvimento acrescenta apenas o WebSocket local do Vite. O servidor Python continua vinculado a loopback e autoriza as origens Tauri e Vite configuradas pelo processo Rust.
- Ao abrir o app desktop, `ensure_orchestrator` conecta a um serviço saudável na porta 8000 ou inicia o sidecar empacotado, define os caminhos locais e aguarda `/health`. O estado da interface mostra a falha de início e permite tentar novamente. Ao encerrar, o app mata apenas o `CommandChild` que armazenou, com grupo de processo habilitado.
- O app empacotado resolve o diretório do usuário por `app_data_dir` do Tauri ou aceita um caminho absoluto definido por `DAIMON_DESKTOP_DATA_DIR`. O `app:dev` mantém o banco em `data/` e `.env` na raiz do repositório. Ambos passam explicitamente `DAIMON_DATA_DIR` e `DAIMON_ENV_FILE` ao sidecar. A configuração permite diretório fora da raiz apenas quando `DAIMON_ALLOW_EXTERNAL_DATA_DIR=1` foi definido pelo processo Tauri.
- O bundle lista somente o executável do sidecar como binário externo. `.env`, SQLite e dados do usuário não são recursos do instalador. A casca não cria o `.env`; as chaves permanecem no diretório de dados do usuário e só o Python as lê.
- `npm run app:dev` e `npm run app:build` geram ícones e empacotam o sidecar Python. O output do sidecar, PyInstaller, Rust, instaladores, `target/` e caches está ignorado pelo Git e direcionado ao pendrive. `npm run verify` valida configuração, CSP, escopo, ícones, testes Python mockados, typecheck, lint e build web sem acessar provedores.
- O sidecar é um executável PyInstaller one-file sem console. O bootloader usa uma pasta temporária do sistema durante a execução e a remove ao sair normalmente. Essa extração temporária pode usar o volume apontado por `%TEMP%` ou `%TMP%`.

## Limites conhecidos

- O projeto não é sistema operacional nem inicializa Linux. A casca Tauri e o build do sidecar estão preparados, mas a compilação e validação em janela nativa dependem de Rust, Microsoft C++ Build Tools e WebView2 no ambiente de construção.
- Não há loop de execução automática de agentes, MCP, A2A, skill autenticada, controle de conta, aprovação criptográfica nem rollback genérico. A shell executa comandos de skill manualmente pelo broker. `process` é uma permissão declarativa futura, sem comando instalado nesta etapa.
- Tarefas são reconstruídas a partir dos planos persistidos. As aprovações são persistidas e auditadas. Uma aprovação autoriza uma chamada de geração de plano ao System Two, sem disparar execução de ferramenta.
- A classificação simulada é heurística demonstrativa e não é adequada a decisões reais de segurança. A triagem externa também não substitui julgamento humano.
- Não há integração de contas, login, telemetria nem chamada automática a provedor enquanto não houver credenciais e modelo configurados.
