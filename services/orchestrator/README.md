# Orquestrador local

API Python local para classificar objetivos com System One, preparar um plano com System Two e fornecer respostas simuladas sem chaves. Esta versão usa exclusivamente a biblioteca padrão do Python: `http.server.ThreadingHTTPServer` oferece o endpoint local e `urllib.request` faz as chamadas HTTP externas. Essa implementação enxuta mantém a execução offline sem dependências que precisariam ser baixadas pelo ambiente atual. `pyproject.toml` registra explicitamente a ausência de pacotes de terceiros.

Não há execução de ferramentas, memória persistente nem logs de corpo, caminho de requisição ou chave. Cada requisição real faz uma chamada HTTP, sem retries, com limite de tempo de 12 segundos e tamanho limitado de resposta.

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
| `ORCHESTRATOR_PORT` | `8000` | Porta local do serviço |
| `ORCHESTRATOR_SHELL_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Origens locais permitidas pelo CORS |

O `.env.example` fica na raiz, sem chaves. O `.env` também fica na raiz e está ignorado pelo Git. Sem chave válida e configuração necessária, a resposta é marcada `simulated: true`, sem tentativa de acesso à rede.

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
- `POST /triage` recebe `{"objective":"..."}` e retorna categoria, dificuldade, risco, confiança quando disponível, probabilidades `noul` e recomendações.
- `POST /plan` recebe `{"objective":"...","triage":{...}}` e retorna resumo, tarefas, responsáveis sugeridos e próximos passos. A resposta não autoriza execução.

Os campos do contrato HTTP são camelCase, exceto as chaves `providers.system_one` e `providers.system_two` em `/health`. A triagem TypeSafe usa `https://api.typesafe.ai/v1/systemone` com perguntas `noul`. Tokens e créditos do provedor permanecem em unidades próprias. O adaptador OpenRouter envia chat completions, pede JSON e valida a saída pelo contrato local. O custo retornado em `usage.cost` é preservado como crédito OpenRouter e não é rotulado como dólar.

Timeouts, erros HTTP e payloads inválidos viram mensagens curtas sem ecoar corpo, cabeçalhos ou credenciais. As respostas do modelo são conteúdo não confiável, validadas antes de chegar à shell.

## Testes

```powershell
services/orchestrator/.venv/Scripts/python.exe services/orchestrator/tests/test_api.py -q
```

Os testes usam funções mockadas e cobrem fallback, triagem TypeSafe, plano OpenRouter, entradas inválidas e erro sanitizado. Nenhum teste chama a rede.
