# Daimon OS

O Daimon OS é um projeto open source para um sistema operacional agent-first. A visão é oferecer um ambiente Linux mínimo e imutável no qual a interface do assistente seja o espaço de trabalho principal, com ferramentas, habilidades e agentes governados por permissões.

## Estado atual

A shell React chama um orquestrador Python local para `/health`, `/triage` e `/plan`. O adaptador System One para Jev/TypeSafe e o adaptador System Two para OpenRouter estão implementados. Sem as chaves locais, os dois fluxos respondem em modo simulado e a interface identifica essa condição. O plano é apresentado para revisão. Nenhuma ferramenta externa é executada.

Não há armazenamento persistente, agente executor, MCP, A2A, Tauri ou imagem Linux. O orçamento da sessão continua demonstrativo. Custos são exibidos na unidade indicada pelo provedor, sem misturar créditos com dólares.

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

No PowerShell, inicie o orquestrador em uma janela:

```powershell
$env:ORCHESTRATOR_PORT = "8000"
services/orchestrator/.venv/Scripts/python.exe services/orchestrator/server.py
```

Inicie a shell em outra janela:

```powershell
npm run dev
```

O endereço padrão da shell é `http://127.0.0.1:5173` e o do orquestrador é `http://127.0.0.1:8000`. A API aceita a origem local padrão. Para usar outra porta Vite, defina `ORCHESTRATOR_SHELL_ORIGINS` no processo do servidor com uma lista de origens separadas por vírgula. Para outro endereço da API, defina `VITE_ORCHESTRATOR_URL` antes de iniciar o Vite.

## Provedores e credenciais

O arquivo `.env.example` lista as variáveis aceitas. Se decidir habilitar os provedores, copie-o para `.env` na raiz e preencha localmente `SYSTEM_ONE_API_KEY`, `SYSTEM_TWO_API_KEY` e `SYSTEM_TWO_MODEL`. O modelo TypeSafe padrão é `jev-latest`. As chaves permanecem no processo Python e nunca são enviadas à shell. `.env` está ignorado pelo Git. Não copie chaves para o código ou para o chat.

Os valores de provedor suportados nesta implementação são `typesafe` em System One e `openrouter` em System Two. A chamada TypeSafe usa `https://api.typesafe.ai/v1/systemone`. OpenRouter usa a API de chat completions com o modelo indicado em `SYSTEM_TWO_MODEL`. O modo de cada resposta indica se a operação foi real ou simulada.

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
- `docs` contém as decisões de arquitetura e o roadmap.

## Licença

Este projeto é distribuído sob a licença MIT. Consulte [`LICENSE`](LICENSE).
