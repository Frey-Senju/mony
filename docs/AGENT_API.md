# Agent API — Fase 1 (propose-only)

API para um agente externo (Frey) ler o Mony e **propor** lançamentos.
Nada aqui cria transação, paga conta ou movimenta dinheiro: toda escrita
do agente cai numa fila de aprovação do usuário.

A planilha “Economias & Organizações” continua sendo a fonte oficial;
o Mony atua como espelho/diff nesta fase.

## Autenticação e escopos

Use uma Personal API Key (`mony_live_...`) no header
`Authorization: Bearer <chave>`. Crie a chave na UI em
**Configurações → Integrações → MCP & API Keys**, preset
**“Agente (propose-only)”**, com os escopos mínimos:

| Escopo | Permite |
|---|---|
| `finance:read` | `GET /agent/v1/pending`, `GET /agent/v1/audit` |
| `digest:read` | `GET /agent/v1/digest` |
| `transactions:propose` | `POST /agent/v1/transactions/propose` |
| `imports:propose` | `POST /agent/v1/imports/preview` |
| `mirror:write` | `POST /agent/v1/sync/sheet-mirror` (calibração planilha→Mony) |

Escopos legados continuam valendo: `read` implica os dois de leitura e
`write` implica os dois de proposta (nunca escrita direta). Não existem
escopos de pagar/transferir/excluir para agente — essas rotas seguem
só com JWT do usuário, e a criação de chave rejeita escopos desconhecidos.

Guarde a chave no cofre; ela é exibida uma única vez. Para revogar:
mesma tela da UI (a chave para de autenticar imediatamente).

## Endpoints

- `GET /agent/v1/digest?since=<ISO>` — vencimentos dos próximos 7 dias
  (recorrências, dívidas, vencimento de cartões), orçamento % por
  categoria vs. limites, metas/reserva com ritmo mensal necessário,
  recorrências divergentes do último lançamento, transações sem
  categoria, candidatos a duplicata e pendências Open Finance novas
  (com conta/categoria sugeridas e confiança heurística quando houver).
- `GET /agent/v1/pending?since=<ISO>&limit=<1..500>&offset=<n>` — fila
  única de aprovações: pendências Open Finance, propostas do agente e
  sugestões de IA. `counts` traz o total da fila (não o tamanho da
  página); pagine com `limit`/`offset` até cobrir o total.
- `POST /agent/v1/transactions/propose` — grava uma proposta
  (`agent_proposals`, status `pending`). **Não cria lançamento.**
  Header `Idempotency-Key` obrigatório: replay com o mesmo payload
  retorna o resultado original; mesma chave com payload diferente → 409.
  A resposta sinaliza `possible_duplicate` quando já existe lançamento,
  pendência Open Finance ou proposta equivalente.
- `POST /agent/v1/imports/preview` — classifica itens de uma importação
  (OFX/CSV/fatura já parseados) como novos/duplicados, sem gravar nada.
- `GET /agent/v1/audit?actor=agent` — trilha de auditoria das escritas
  do agente (chave, idempotency key, ação).

Rate limit: 120 req/min por chave (além do limite global por IP).

## Open Finance em tempo (quase) real

Fluxo existente + endurecido nesta fase:

1. Compra entra no banco → Pluggy atualiza o item → webhook
   `POST /open-finance/pluggy/webhook` (`item/updated` /
   `transactions/created`) dispara o sync da conta vinculada.
   O `webhookUrl` é registrado automaticamente ao gerar o connect token.
2. O sync busca as transações na Pluggy com credenciais do servidor
   (o corpo do webhook nunca é tratado como dado financeiro), aplica
   dedup em 3 camadas + regras de categoria do usuário/classificador e
   **enfileira** em `of_pending_transactions` — nunca lança direto.
3. Havendo pendência nova, o usuário recebe notificação no app + Web
   Push, e o agente enxerga em `GET /agent/v1/pending`/`digest` para
   avisar e propor aprovação. Aprovar/rejeitar continua sendo ação do
   usuário na tela de conexões.
4. Rede de segurança: cron diário (10:00 UTC) sincroniza as contas
   Pluggy e o botão de sync manual continua existindo. Ou seja: com
   webhook configurado é orientado a evento; sem ele, a latência é a
   do cron/manual — não é polling contínuo.

### Assinatura do webhook (configuração do dono, uma vez)

Sem segredo, a Pluggy entrega o webhook sem assinatura e o Mony aceita
com aviso em log (o sync rebusca os dados na Pluggy). Para fechar:

1. Dashboard Pluggy → aplicação → **Configure → Webhooks** →
   **Generate signing secret** (só o Owner; o segredo `whsec_...`
   aparece uma vez).
2. No Vercel, projeto `mony-api` → Environment Variables →
   `PLUGGY_WEBHOOK_SECRET` = segredo gerado (produção). Redeploy.
3. A partir daí o Mony valida `X-Pluggy-Signature`
   (HMAC-SHA256 de `<t>.<corpo bruto>`, tolerância de 5 min) e rejeita
   entregas inválidas com 401. Na rotação, `PLUGGY_WEBHOOK_SECRET_OLD`
   é aceito em paralelo.

Também é preciso consentimento Open Finance ativo (item conectado no
app) — sem item, não há evento.

## Schema / migration

Migration Alembic `20261212_0013` cria `agent_operations`,
`agent_proposals` e as colunas de ator em `audit_log`. Como o deploy
serverless no Vercel não roda Alembic, a primeira requisição autenticada
do agente garante esse schema de forma idempotente; rodar a migration
antes ou depois é no-op para objetos existentes.

## Reverter

- Revogar a chave do agente na UI corta o acesso na hora.
- Reverter o PR remove as rotas; as tabelas novas podem ficar (não são
  lidas pelo restante do app) ou ser removidas com
  `alembic downgrade 20261126_0012`.


## Diagnóstico Open Finance e espelho da planilha

- `GET /agent/v1/open-finance/status` (`finance:read`) — diagnóstico somente
  leitura: contas vinculadas, última sincronização/erro, consentimento,
  status ao vivo do item Pluggy, contagem de pendências por status, jobs
  recentes e lista `diagnosis`. Sem saldos nem dados bancários sensíveis.
  Erros de sync (webhook/cron/manual) são persistidos em
  `last_sync_error`/`sync_status` em vez de sumirem no log.
- `GET /agent/v1/state?month=YYYY-MM` (`finance:read`) — snapshot completo
  para auditoria/backup: contas, categorias, budgets, limites, metas,
  recorrências, regras de categorização, totais mensais e transações do mês.
- `POST /agent/v1/sync/sheet-mirror` (`mirror:write`, ou preset completo da
  Fase 1) — calibração inicial planilha→Mony, idempotente
  (`Idempotency-Key` obrigatório) e auditada: budgets, limite total, meta,
  recorrências (auto_create desligado; a fila de aprovação do Open Finance é
  a porta de entrada), regras de categorização aprendidas da planilha,
  transações upsert por `external_id` com dedup multiset contra o que já
  existe de outra fonte, dispensa de sugestões IA obsoletas e soft-delete
  apenas de ids explicitamente listados. Nunca paga nem movimenta dinheiro.
  A planilha é a base correta atual de calibração; o regime destino é o
  Mony automatizado via Open Finance com o agente categorizando e mantendo
  limites/metas/recorrências.
