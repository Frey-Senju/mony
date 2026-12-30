# Mony on Google Cloud Run (`us-east1` · 100% Free Tier)

Guia operacional da **EPIC-022** para rodar `mony-api` (FastAPI) e `mony-web` (Next.js 14 standalone) no Google Cloud Run em **`us-east1`** (região Tier 1 *Always Free*), mantendo custo **US\$ 0/mês** para uso pessoal/baixo tráfego sem perder nenhuma feature da Vercel.

## Por que `us-east1` + essas travas?
- **Cloud Run Always Free** (2 milhões de requisições, 180k vCPU-s, 360k GiB-s/mês) aplica-se a regiões **Tier 1** (`us-east1`, `us-central1`, `us-west1`).
- **`--min-instances=0 --max-instances=2 --cpu-throttling`**: scale-to-zero com teto rígido contra picos inesperados.
- **Artifact Registry cleanup policy** (`ar-cleanup-policy.json`): mantém somente as **2 imagens mais recentes**, ficando abaixo dos **0,5 GB grátis/mês**.
- **Secret Manager**: mantém exatamente **6 segredos ativos** (1 versão ativa cada) = **100% dentro da cota gratuita** (6 versões ativas/mês).
- **Cloud Scheduler**: 1 job (`/cron/daily`) de **3 jobs grátis/mês**.

---

## Passo 1 — Bootstrap do Projeto GCP (Onda 2)

No Windows (PowerShell):
```powershell
gcloud auth login
.\infra\cloud-run\setup-gcp.ps1 -ProjectId "<SEU_PROJECT_ID>"
```

No Linux / macOS / Cloud Shell:
```bash
export PROJECT_ID="<SEU_PROJECT_ID>"
bash infra/cloud-run/setup-gcp.sh
```

> **Recomendado**: crie um **Budget Alert de US\$ 1/mês** no console em *Billing → Budgets & alerts* para monitoramento preventivo.

---

## Passo 2 — Sincronizar os 6 Segredos no Secret Manager

1. Copie `infra/cloud-run/.env.cloudrun.example` para `.env.cloudrun.local` (já ignorado pelo `.gitignore`) e preencha os valores reais da Vercel.
2. Execute:
```powershell
.\infra\cloud-run\sync-secrets.ps1 -ProjectId "<SEU_PROJECT_ID>" -EnvFile ".env.cloudrun.local"
```
3. Apague `.env.cloudrun.local` se não quiser manter segredos no disco local.

---

## Passo 3 — Deploy Inicial & Cloud Scheduler (Onda 3)

Com o bootstrap e segredos prontos, execute o deploy paralelo (usa Cloud Build remoto, não precisa de Docker local):
```powershell
.\infra\cloud-run\deploy-initial.ps1 -ProjectId "<SEU_PROJECT_ID>"
.\infra\cloud-run\setup-scheduler.ps1 -ProjectId "<SEU_PROJECT_ID>" -TestRun
```

Para ativar o **deploy automático a cada `git push` na `main`**, copie o workflow pronto `infra/cloud-run/github-actions-deploy-cloud-run.yml` para `.github/workflows/deploy-cloud-run.yml` (requer escopo `workflow` no GitHub) e cadastre em **GitHub → Settings → Secrets and variables → Actions → Variables** os 5 valores impressos pelo `setup-gcp.ps1` (`GCP_PROJECT_ID`, `GCP_REGION`, `GCP_AR_REPO`, `GCP_WIF_PROVIDER`, `GCP_DEPLOYER_SA`). O workflow fica inativo (skip seguro) até essas variáveis serem cadastradas.

---

## Passo 4 — Verificação & Cutover Zero-Downtime (Onda 4)
1. Verifique `GET https://<mony-api-url>/health/diagnostics` (Pluggy, Gemini, Resend, VAPID, Cron, Sentry).
2. Teste o app completo em `https://<mony-web-url>` (login, Open Finance, dashboard, gráficos, IA, SINACOR, Light/Dark).
3. Atualize o webhook da Pluggy e `FRONTEND_URL` / `BACKEND_URL` / `CORS_ORIGINS`.
4. Pause o Vercel Cron em `apps/api/vercel.json` somente após confirmar o primeiro disparo bem-sucedido do `mony-cron-daily` no Cloud Scheduler.
