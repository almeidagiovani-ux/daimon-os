# Daimon OS

O Daimon OS é um projeto open source para um sistema operacional agent-first. A visão é oferecer um ambiente Linux mínimo e imutável no qual a interface do assistente seja o espaço de trabalho principal, com ferramentas, habilidades e agentes governados por permissões.

## Estado atual

A shell React chama um orquestrador Python local para saúde, triagem, estimativas e planejamento. Os adaptadores Jev/TypeSafe e OpenRouter estão implementados. Sem as chaves locais, os dois fluxos respondem em modo simulado e a interface identifica essa condição. Objetivos, triagens, planos, limites de orçamento, aprovações, memórias e eventos de auditoria são persistidos em SQLite local. A memória não é incluída automaticamente em solicitações aos provedores. O plano é apresentado para revisão. Nenhuma ferramenta externa é executada.

Não há agente executor, MCP, A2A, Tauri ou imagem Linux. O orçamento local limita estimativas e reservas em USD por objetivo e por dia UTC. Custos devolvidos pelo provedor em unidades próprias são mostrados separadamente, sem conversão presumida para dólares.

## Rodar a interface e o orquestrador

Requisitos de desenvolvimento: Node.js 20 ou superior, npm e Python 3.11 ou superior.

Na raiz do repositório, instale as dependências do frontend:

```powershell
npm install
```

Prepare um ambiente virtual Python dentro do repositório. O serviço usa somente a biblioteca padrão, então não baixa dependências:

```powershell
python -m venv --without-pip services/orchestrator/.venv
```

No PowerShell, inicie shell e orquestrador em uma linha, mantendo o processo Python em segundo plano:

```powershell
Start-Process -WindowStyle Hidden -FilePath '.\services\orchestrator\.venv\Scripts\python.exe' -ArgumentList '.\services\orchestrator\server.py'; npm run dev
```

O comando inicia o orquestrador em `http://127.0.0.1:8000` e a shell em `http://127.0.0.1:5173`. A API aceita a origem local padrão. Para usar outra porta Vite, defina `ORCHESTRATOR_SHELL_ORIGINS` no processo do servidor com uma lista de origens separadas por vírgula. Para outro endereço da API, defina `VITE_ORCHESTRATOR_URL` antes de iniciar o Vite.

O banco é criado em `data/daimon.sqlite3`. `DAIMON_DATA_DIR` aceita um caminho relativo à raiz ou absoluto dentro do repositório. Os arquivos SQLite e auxiliares WAL estão ignorados pelo Git. O banco local não é criptografado, então a proteção do dispositivo e do volume é importante.

## Provedores e credenciais

O arquivo `.env.example` lista as variáveis aceitas. Se decidir habilitar os provedores, copie-o para `.env` na raiz e preencha localmente `SYSTEM_ONE_API_KEY`, `SYSTEM_TWO_API_KEY` e `SYSTEM_TWO_MODEL`. O modelo TypeSafe padrão é `jev-latest`. As chaves permanecem no processo Python e nunca são enviadas à shell. `.env` está ignorado pelo Git. Não copie chaves para o código ou para o chat.

Os valores de provedor suportados nesta implementação são `typesafe` em System One e `openrouter` em System Two. A chamada TypeSafe usa `https://api.typesafe.ai/v1/systemone`. OpenRouter usa a API de chat completions com o modelo indicado em `SYSTEM_TWO_MODEL`. O modo de cada resposta indica se a operação foi real ou simulada.

Os limites iniciais são US$ 0,50 por objetivo e US$ 2,00 por dia UTC. A shell permite editá-los e definir um limite específico para cada objetivo. Para estimar chamadas reais, configure `SYSTEM_TWO_INPUT_USD_PER_1K_TOKENS` e `SYSTEM_TWO_OUTPUT_USD_PER_1K_TOKENS` com a tarifa do modelo selecionado. A estimativa usa aproximadamente um token por quatro caracteres de prompt e reserva até 500 tokens de saída. Se a tarifa não estiver configurada, o custo fica como “não informado” e o portão solicita aprovação antes de chamar o System Two. O modo simulado estima US$ 0 porque nenhuma chamada é feita. Aprovações persistem no SQLite, expiram em 24 horas e liberam uma única geração de plano. Elas não executam ferramentas.

## Verificações

Com o `.venv` criado, rode os testes mockados e as verificações da shell com um comando:

```powershell
npm run verify
```

Os testes dos provedores usam funções mockadas e não acessam a rede. As verificações do frontend também podem ser executadas separadamente:

```powershell
npm run typecheck
npm run lint
npm run build
```

## Estrutura

- `apps/shell` contém a interface React, TypeScript e Tailwind, com estado Zustand e chamadas somente à API local.
- `packages/protocol` define os contratos compartilhados entre shell e API.
- `services/orchestrator` contém o serviço HTTP Python, os adaptadores Jev/TypeSafe e OpenRouter, e os testes mockados.
- `data/daimon.sqlite3` é o armazenamento local, fora do controle de versão, para memórias, objetivos e linha do tempo.
- `docs` contém as decisões de arquitetura e o roadmap.

## Licença

Este projeto é distribuído sob a licença MIT. Consulte [`LICENSE`](LICENSE).
