# EPIC-022: Migração Vercel → Google Cloud Run (Zero-Downtime & Full Parity)

**Status**: 🚧 IN PROGRESS (Onda 1 concluída — Perfil **Opção A: `us-east1` 100% Free Tier**)  
**Priority**: P1  
**Created**: 2026-12-30  
**Branch**: `feat/epic-022-cloud-run-migration`  
**Target Region**: `us-east1` (South Carolina — Tier 1 *Always Free*: 2M reqs, 180k vCPU-s, 360k GiB-s/mês)  
**Scaling Guardrails**: `--min-instances=0 --max-instances=2` + Budget Alert US\$ 1 + Artifact Registry cleanup policy (≤ 2 imagens)  
**Services**: `mony-api` (FastAPI) + `mony-web` (Next.js 14 standalone) + Cloud Scheduler (`/cron/daily`) + Artifact Registry + Secret Manager

---

## 1. Objetivo & Garantias

Migrar 100% da hospedagem do Mony (`apps/api` e `apps/web`) da Vercel para o **Google Cloud Run** com:
- **Zero perda de features**: Open Finance (Pluggy + webhooks), Cron diário (`/cron/daily`), Mony IA/Gemini, Valuer B3, Importador SINACOR, Web Push (VAPID), E-mail (Resend), OpenGraph Image, MCP/Agent, Modo Privacidade e Light/Dark Mode intactos.
- **Ganho real de desempenho e estabilidade**:
  - Execução em **São Paulo (`southamerica-east1`)** para ambos os serviços (menor RTT no Brasil).
  - Timeout configurável até **300s** na API (fim dos timeouts de serverless em sync Pluggy, IA e Valuer B3).
  - Containers persistentes (rate-limit `slowapi` e caches de cotação B3 mantidos em memória; `--min-instances=1` opcional para zero cold start).
- **Zero-downtime & Rollback instantâneo**: deploy paralelo no Cloud Run apontando para o mesmo Supabase PostgreSQL enquanto a Vercel continua ativa como fallback até a validação completa.

---

## 2. Arquitetura Alvo

```mermaid
flowchart LR
  User["Usuário (Web / PWA)"] -->|"HTTPS (opcional: Cloudflare CDN)"| Web["Cloud Run: mony-web\nNext.js 14 standalone\nus-east1 (Tier 1 Free)"]
  Web -->|"REST / JSON"| Api["Cloud Run: mony-api\nFastAPI + Uvicorn\nus-east1 (Tier 1 Free)"]
  Sched["Cloud Scheduler\n0 10 * * * UTC"] -->|"GET /cron/daily\nBearer CRON_SECRET"| Api
  Pluggy["Pluggy Open Finance"] -->|"Webhooks"| Api
  Api -->|"Supavisor / SSL"| DB[("Supabase PostgreSQL\n(sem migração de dados)")]
  SM["GCP Secret Manager"] -.->|"Secrets injetados"| Api
  SM -.->|"Secrets / Env"| Web
  GH["GitHub Actions\n(WIF sem chave JSON)"] -->|"Build & Push"| AR["Artifact Registry"]
  AR -->|"Deploy contínuo"| Web
  AR -->|"Deploy contínuo"| Api
```

---

## 3. Ondas & Stories

### Onda 1 — Containerização & Compatibilidade Cloud Run (Código no Repositório) ✅
*Objetivo: preparar o monorepo para rodar em containers Cloud Run sem quebrar a Vercel atual.*

- [x] **Story 22.1 — Next.js Standalone & OpenGraph Node.js (`apps/web`)**:
  - `output: 'standalone'` habilitado em `apps/web/next.config.js`.
  - Mantido `export const runtime = 'edge'` em `apps/web/app/opengraph-image.tsx` (o servidor `standalone` do Next.js executa o Edge Runtime embutido dentro do próprio container Node.js no Cloud Run, evitando bug do `@vercel/og` Node em build Windows).
  - Criado `apps/web/app/api/health/route.ts` (`200 { status: "ok", service: "mony-web" }`).
  - Criado `apps/web/Dockerfile` multi-stage (`node:20-alpine`, usuário não-root `nextjs`, porta `8080`).

- [x] **Story 22.2 — Container FastAPI Otimizado (`apps/api`)**:
  - Criado `apps/api/Dockerfile` multi-stage (`python:3.12-slim`, `uvicorn` com `--proxy-headers`, usuário não-root `appuser`, porta `8080`).
  - Criado `.dockerignore` na raiz do monorepo.
  - Adicionado suporte configurável `DB_POOL_MODE=null|queue` em `apps/api/database/base.py` mantendo `NullPool` como padrão para Supabase Supavisor + scale-to-zero.

- [x] **Story 22.3 — Validação Local de Build & Containers**:
  - `next lint`, `tsc --noEmit`, `jest --no-coverage` (108 testes) e `next build` (emitindo `.next/standalone/apps/web/server.js`) validados.

---

### Onda 2 — Infraestrutura GCP & Provisionamento Seguro (IaC / Scripts)
*Objetivo: criar os recursos no Google Cloud de forma reproduzível e segura.*

- **Story 22.4 — Bootstrap do Projeto GCP**:
  - Habilitar APIs necessárias: `run.googleapis.com`, `artifactregistry.googleapis.com`, `secretmanager.googleapis.com`, `cloudscheduler.googleapis.com`, `cloudbuild.googleapis.com`, `iamcredentials.googleapis.com`.
  - Criar repositório Docker no **Artifact Registry** (`southamerica-east1-docker.pkg.dev/<PROJECT_ID>/mony`).
  - Criar Service Accounts com princípio de menor privilégio:
    - `mony-api-sa`: acesso somente leitura (`secretmanager.secretAccessor`) aos secrets da API.
    - `mony-web-sa`: acesso mínimo para servir o frontend.
    - `mony-deployer-sa`: permissões para push no Artifact Registry e deploy no Cloud Run (usada pelo GitHub Actions via Workload Identity Federation).

- **Story 22.5 — Migração de Secrets para o GCP Secret Manager**:
  - Inventariar e cadastrar todos os segredos hoje na Vercel no Secret Manager (sem nunca commitar valores no Git):
    - `DATABASE_URL`, `DB_SCHEMA`, `JWT_SECRET`, `ENCRYPTION_KEY`, `CRON_SECRET`
    - `PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET`, `PLUGGY_WEBHOOK_SECRET`
    - `GEMINI_API_KEY` / `OPENAI_API_KEY` / `GROQ_API_KEY`
    - `RESEND_API_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `SENTRY_DSN`
  - Configurar variáveis de URL (`FRONTEND_URL`, `BACKEND_URL`, `CORS_ORIGINS`, `NEXT_PUBLIC_API_URL`) apontando para as novas URLs do Cloud Run / domínio customizado.

- **Story 22.6 — Script Idempotente de Provisionamento (`infra/cloud-run/`)**:
  - Criar `infra/cloud-run/setup-gcp.sh` (e guia `infra/cloud-run/README.md`) documentando todos os comandos `gcloud` com flags explícitas para reproduzir ou auditar o ambiente.

---

### Onda 3 — Deploy Paralelo, Cloud Scheduler & CI/CD no GitHub Actions
*Objetivo: subir `mony-api` e `mony-web` em produção paralela e automatizar deploys no `push` para `main`.*

- **Story 22.7 — Deploy Inicial dos Serviços Cloud Run**:
  - Deploy `mony-api` em `southamerica-east1`:
    - `1 vCPU`, `1 GiB RAM`, `--timeout=300`, `--concurrency=80`, `--min-instances=0` (ou `1` para zero cold start), `--max-instances=5`, `--allow-unauthenticated`.
    - Startup probe em `GET /health`.
  - Deploy `mony-web` em `southamerica-east1`:
    - `1 vCPU`, `512 MiB` (ou `1 GiB`), `--timeout=60`, `--concurrency=80`, `--min-instances=0` (ou `1`), `--max-instances=5`, `--allow-unauthenticated`.
    - Build com `--build-arg NEXT_PUBLIC_API_URL=https://<mony-api-url>`.
    - Startup probe em `GET /api/health`.

- **Story 22.8 — Substituição do Vercel Cron pelo Cloud Scheduler**:
  - Criar job `mony-cron-daily` em `southamerica-east1` com agenda `0 10 * * *` (UTC, idêntica a `apps/api/vercel.json`) chamando `GET https://<mony-api-url>/cron/daily` com header `Authorization: Bearer <CRON_SECRET>`.
  - Testar disparo manual (`gcloud scheduler jobs run mony-cron-daily`) e confirmar resposta HTTP `200`.

- **Story 22.9 — Pipeline CI/CD Contínuo (`.github/workflows/deploy-cloud-run.yml`)**:
  - Autenticação via **Workload Identity Federation** (`google-github-actions/auth@v2`, sem chaves JSON estáticas).
  - Deploy condicional por path (`apps/api/**` → `mony-api`; `apps/web/**` ou `packages/shared/**` → `mony-web`) após aprovação dos testes do CI (`ci.yml`).
  - Smoke test automático pós-deploy em `/health` e `/api/health`.

---

### Onda 4 — Validação Ponta-a-Ponta, CDN/Domínio & Cutover Zero-Downtime
*Objetivo: validar 100% das funcionalidades no Cloud Run, virar tráfego/webhooks e desativar a Vercel com segurança.*

- **Story 22.10 — Smoke Test Completo & Paridade Funcional**:
  - Validar no ambiente Cloud Run ao vivo:
    - `/health/diagnostics` (confirmar todos os canais: Pluggy, Gemini, Resend, VAPID, Cron, Sentry).
    - Login, 2FA, cadastro, recuperação de senha, Light/Dark Mode e `/opengraph-image`.
    - Dashboard Hero (Open Finance saldo unificado + comprometido), gráficos Recharts, edição inline sem micro-reload, Lançamentos, Investimentos/Valuer B3, SINACOR, Relatórios/Exportação CSV/XLSX e Modo Privacidade (`Shift+P`).
  - Medir latência P50/P95 comparada à Vercel.

- **Story 22.11 — Domínio Customizado, CDN & Webhooks**:
  - Configurar mapeamento de domínio customizado no Cloud Run (ou Cloudflare proxy grátis na frente para CDN global de `_next/static/*` + WAF).
  - Atualizar URL de webhook na Pluggy para `https://<mony-api>/open-finance/pluggy/webhook`.
  - Atualizar `CORS_ORIGINS`, `FRONTEND_URL` e `BACKEND_URL` no `mony-api` para o domínio final.

- **Story 22.12 — Observabilidade, Alertas & Desligamento da Vercel**:
  - Configurar alertas básicos no Cloud Monitoring (taxa de erro 5xx > 1%, falha no `mony-cron-daily`, orçamento mensal / Budget Alert no GCP Billing).
  - Manter a Vercel em standby por 48h após o cutover (plano de rollback imediato via DNS/webhook) e então pausar o Cron da Vercel (para evitar execução duplicada de `/cron/daily`) e desligar os projetos na Vercel.

---

## 4. Estimativa de Custo Mensal (Cloud Run `southamerica-east1`)

| Perfil | `mony-api` | `mony-web` | Estimativa Mensal |
|---|---|---|---|
| **Scale-to-zero** (`min-instances=0`, uso pessoal/baixo tráfego) | 1 vCPU / 1 GiB | 1 vCPU / 512 MiB | **US\$ 0 – US\$ 5 / mês** (coberto quase todo pelo Free Tier mensal do Cloud Run: 2M reqs, 180k vCPU-s, 360k GiB-s) |
| **Sempre quente** (`min-instances=1` só na API, web em 0) | 1 vCPU / 1 GiB (idle) | 1 vCPU / 512 MiB | **~US\$ 15 – US\$ 25 / mês** (zero cold start na API) |

---

## 5. Decisões Necessárias Antes de Iniciar

1. **Projeto GCP**: Você já tem um `PROJECT_ID` com billing ativo no Google Cloud ou quer criar/usar um novo?
2. **Cold start vs. custo**: Prefere começar com `--min-instances=0` (quase grátis, ~1–2s de cold start após inatividade) ou `--min-instances=1` na API (sempre quente)?
3. **Domínio / CDN**: Vai usar as URLs `.run.app` inicialmente ou já quer conectar um domínio próprio (com ou sem Cloudflare)?
4. **Banco de Dados**: Confirmamos manter o **Supabase PostgreSQL** atual (zero risco de migração de dados) nessa EPIC?
