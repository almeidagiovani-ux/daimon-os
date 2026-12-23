# Orquestrador local

API Python local para classificar objetivos com System One, preparar planos com System Two, executar tarefas governadas por skills, persistir dados SQLite e fornecer respostas simuladas sem chaves. O serviço usa a biblioteca padrão do Python: `http.server.ThreadingHTTPServer` oferece o endpoint local, `urllib.request` faz as chamadas HTTP externas e `sqlite3` gerencia o armazenamento. `pyproject.toml` registra explicitamente a ausência de pacotes de terceiros.

Ferramentas só são chamadas pelo broker e nunca são incluídas em retries silenciosos. Cada requisição real faz uma chamada HTTP, sem retries, com limite de tempo de 12 segundos e tamanho limitado de resposta. Memórias nunca são incluídas automaticamente nos prompts dos provedores.

## Configuração

As variáveis são lidas do `.env` na raiz do repositório e do ambiente do processo. O servidor só habilita provedores reais quando esse `.env` existe. Nesse caso, variáveis já exportadas no ambiente prevalecem sobre o arquivo local.

| Variável | Padrão | Uso |
| --- | --- | --- |
| `SYSTEM_ONE_PROVIDER` | `typesafe` | Adaptador implementado para TypeSafe/Jev |
| `SYSTEM_ONE_API_KEY` | vazio | Chave mantida no servidor local |
| `SYSTEM_ONE_MODEL` | `jev-latest` | Alias ou modelo TypeSafe |
| `SYSTEM_TWO_PROVIDER` | `openrouter` | Adaptador implementado para OpenRouter |
| `SYSTEM_TWO_API_KEY` | vazio | Chave mantida no servidor local |
| `SYSTEM_TWO_MODEL` | vazio | Slug do modelo OpenRouter |
| `SYSTEM_TWO_INPUT_USD_PER_1K_TOKENS` | vazio | Tarifa de entrada do System Two por 1.000 tokens, em USD |
| `SYSTEM_TWO_OUTPUT_USD_PER_1K_TOKENS` | vazio | Tarifa de saída do System Two por 1.000 tokens, em USD |
| `DAIMON_DEFAULT_OBJECTIVE_BUDGET_USD` | `0.50` | Limite padrão em USD para cada objetivo |
| `DAIMON_DAILY_BUDGET_USD` | `2.00` | Limite diário em USD, calculado em UTC |
| `ORCHESTRATOR_PORT` | `8000` | Porta local do serviço |
| `ORCHESTRATOR_SHELL_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Origens locais permitidas pelo CORS |
| `DAIMON_DATA_DIR` | `data` | Diretório local do banco, relativo à raiz ou absoluto dentro do repositório |
| `DAIMON_INBOX_DIR` | `<DAIMON_DATA_DIR>/inbox` | Pasta local observada para arquivos de entrada; pode ser caminho relativo ao diretório de dados ou caminho absoluto |
| `DAIMON_ENV_FILE` | `.env` na raiz | Caminho explícito do arquivo local de variáveis |
| `DAIMON_ALLOW_EXTERNAL_DATA_DIR` | vazio | Somente o launcher desktop define `1` para permitir dados fora do repositório |
| `DAIMON_MAX_EXECUTABLE_TASKS_PER_PLAN` | `4` | Máximo de tarefas com chamada de skill processadas por plano, entre 0 e 100 |
| `DAIMON_MAX_TOOL_CALLS_PER_OBJECTIVE` | `8` | Máximo de chamadas de ferramenta iniciadas por objetivo, entre 0 e 1.000 |

O banco padrão é `data/daimon.sqlite3`, ignorado pelo Git junto com arquivos WAL e SHM. SQLite não cifra o arquivo. A proteção do dispositivo e do volume é responsabilidade do ambiente local.

No app Tauri empacotado, `DAIMON_DATA_DIR` aponta para `app_data_dir` do Tauri ou para o caminho absoluto escolhido em `DAIMON_DESKTOP_DATA_DIR`. SQLite fica fora do repositório e do instalador. O modo `app:dev` mantém o banco em `data/` e `.env` na raiz. A exceção de caminho externo só é aceita quando `DAIMON_ALLOW_EXTERNAL_DATA_DIR=1` é definido pelo launcher desktop. O build usa PyInstaller apenas para gerar o sidecar, sem adicionar pacote de terceiros ao serviço Python.

No modo navegador, `.env.example` e `.env` ficam na raiz, e `.env` está ignorado pelo Git. No modo desktop, o processo Tauri passa um caminho para `.env` dentro da pasta de dados do usuário. O app não cria esse arquivo. Sem chave válida e configuração necessária, a resposta é marcada `simulated: true`, sem tentativa de acesso à rede.

## Skills e broker

Os manifestos ficam em `skills/<nome>/skill.json`. `GET /skills` lista apenas skills válidas e informa erros de manifesto. `POST /tools/execute` recebe `skillId`, `commandId`, `parameters` tipados e `actor`; o broker valida a chamada antes de qualquer efeito. `GET /approvals` e as rotas existentes de decisão administram pedidos de ferramenta como `external_action`. Aprovar consome a autorização uma única vez e revalida o hash e as permissões do manifesto.

O System Two recebe os manifestos instalados sem segredos nem memórias. Cada tarefa do plano pode omitir `tool` e continuar manual, ou trazer `{ "skillId": "...", "commandId": "...", "parameters": { ... } }`. Antes de salvar o plano, os IDs e parâmetros são verificados contra o manifesto atual. `POST /objectives/{id}/execution` inicia o executor sequencial, `GET /objectives/{id}/execution` lê o progresso persistido, e `GET /objectives` inclui `planExecution` em cada registro. O executor marca tarefas manuais sem declarar que foram realizadas, pausa em aprovação, retoma após liberação única e interrompe a fila após recusa, falha ou limite atingido. Se o processo reiniciar durante uma chamada, o resultado fica como falha incerta e não há repetição automática.

`DAIMON_TOOL_PERMISSIONS` é uma lista separada por vírgulas. O padrão é `read_files`. Permissões ausentes, risco alto e comandos com `requiresApproval` criam pedidos em vez de executar. A pasta de trabalho é `<DAIMON_DATA_DIR>/workspace` ou o caminho de `DAIMON_WORKSPACE_DIR`. Leitura tem limite de 64 KiB e escrita, sempre aprovada, 32 KiB. A skill `public-web` só faz GET HTTP(S) público, sem login, cookies, formulários ou ações de escrita. A linha do tempo registra ator, skill, comando, parâmetros resumidos sem conteúdo e resultado.

## Caixa de entrada local

`GET /inbox` lista itens e aceita os filtros `state`, `classification`, `limit` e `offset`. `POST /inbox` recebe `{ "subject": "...", "sender": "...", "body": "..." }` e triage o item com System One. `POST /inbox/scan` verifica a pasta sem remover arquivos. O servidor também a observa a cada cinco segundos. São aceitos `.txt`, `.md` e `.eml` UTF-8 com 1 a 64 KiB, deduplicados por hash SHA-256.

`GET /inbox/{id}` lê o item completo. `POST /inbox/{id}/seen`, `/archive` e `/important` registram ou aplicam decisões locais. A conversão usa `POST /triage` com `inboxItemId` e segue o fluxo de orçamento/planejamento da aplicação. Nenhum desses endpoints envia resposta ao remetente.

A triagem envia ao System One somente o assunto, remetente e até 6.000 caracteres do corpo quando a chave está configurada. Confiança abaixo de 72%, erro e fallback simulado ficam aguardando decisão. O fallback não inventa confiança calibrada. Conteúdo de mensagem não é anexado a memórias nem incluído nos eventos da linha do tempo. A conversão manual em objetivo pode chamar os provedores conforme a configuração e os portões de orçamento já existentes.

## Executar

Crie um ambiente virtual local, sem instalar pip nem baixar pacotes:

```powershell
python -m venv --without-pip services/orchestrator/.venv
```

Da raiz do repositório:

```powershell
services/orchestrator/.venv/Scripts/python.exe services/orchestrator/server.py
```

## API

- `GET /health` informa modo, provedor, modelo e se cada adaptador está configurado. Não retorna segredos.
- `POST /triage` recebe `{"objective":"..."}`, registra o objetivo e retorna um `objectiveId`, categoria, dificuldade, risco, confiança quando disponível, probabilidades `noul` e recomendações.
- `POST /plan/prepare` valida a triagem persistida sem aceitar alterações do cliente, calcula a estimativa antes da chamada e responde `ready` ou `approval_required`. Custo real sem tarifa configurada fica desconhecido e pede aprovação. Triagem de risco alto também abre aprovação.
- `POST /plan` recebe `objectiveId` e `estimateId` emitidos pela preparação, revalida os limites antes da chamada, e só então gera o plano. A resposta não autoriza execução de ferramentas.
- `POST /objectives/{id}/execution` processa tarefas na ordem por ação explícita da shell. `GET /objectives/{id}/execution` consulta estados, ator, evidência resumida, aprovação pendente e referência de evento por tarefa. Limites de skill por plano e chamadas por objetivo são declarados no ambiente.
- `GET /budget` e `PUT /budget` consultam e editam limites padrão e diário. `GET /objectives/{id}/budget` e `PUT /objectives/{id}/budget` leem ou definem o limite de um objetivo.
- `GET /approvals?status=pending|approved|rejected|expired|all` lista pedidos persistidos. `GET /approvals/{id}` lê um pedido. `POST /approvals/{id}/approve` e `/reject` registram decisão e horário. Aprovar libera apenas a próxima geração de plano daquele pedido, uma vez. Nenhuma ferramenta externa é executada.
- `GET /objectives` e `GET /objectives/{id}` leem os objetivos, triagens e planos persistidos.
- `GET /memories` e `GET /memories/{id}` leem memórias locais. `POST /memories`, `PUT /memories/{id}` e `DELETE /memories/{id}` criam, alteram e removem registros tipados com título, conteúdo, evidência e datas. Somente a shell pede confirmação antes de remover.
- `GET /timeline?limit=50&offset=0` lê eventos persistidos por páginas. A API não oferece edição nem remoção de eventos, e o SQLite bloqueia alterações e exclusões com triggers.

As operações de listagem usam `limit` entre 1 e 100 e `offset` não negativo. Os registros de memória são locais. Chamadas de triagem e plano recebem somente o objetivo e a triagem, sem consultar a tabela de memórias.

Os campos do contrato HTTP são camelCase, exceto as chaves `providers.system_one` e `providers.system_two` em `/health`. A triagem TypeSafe usa `https://api.typesafe.ai/v1/systemone` com perguntas `noul`. Tokens e créditos do provedor permanecem em unidades próprias. O adaptador OpenRouter envia chat completions, pede JSON e valida a saída pelo contrato local. O custo retornado em `usage.cost` é preservado como crédito OpenRouter e não é rotulado como dólar. O valor real em USD só é registrado quando o provedor o informa como dólar. Tarifa estimada usa cerca de um token por quatro caracteres de prompt e no máximo 500 tokens de saída, a partir das duas taxas configuradas. O orçamento agrega gasto real em USD e reservas em execução, sem somar unidades do provedor.

Timeouts, erros HTTP e payloads inválidos viram mensagens curtas sem ecoar corpo, cabeçalhos ou credenciais. As respostas do modelo são conteúdo não confiável, validadas antes de chegar à shell.

## Testes

```powershell
services/orchestrator/.venv/Scripts/python.exe services/orchestrator/tests/test_api.py -q
```

Os testes usam funções mockadas e cobrem fallback, triagem TypeSafe, plano OpenRouter com chamada tipada de skill, execução sequencial, pausa e retomada de aprovação de uso único, recusa, falha sem retry, tarefas manuais, limites por plano e objetivo, reinício sem reexecução e eventos por tarefa. Também cobrem CRUD de memória, eventos imutáveis, isolamento de memória, erros sanitizados, migração e deduplicação da caixa de entrada. Nenhum teste chama a rede.
