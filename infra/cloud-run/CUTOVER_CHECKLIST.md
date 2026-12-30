# Checklist de Cutover Zero-Downtime (Vercel → Google Cloud Run)

Siga esta ordem exata para migrar o tráfego de produção do Mony sem downtime e com rollback imediato por 48h.

---

## 1. Validação Automatizada (Onda 4 — Story 22.10)
```powershell
.\infra\cloud-run\verify-parity.ps1 `
  -ApiUrl "https://<mony-api>.a.run.app" `
  -WebUrl "https://<mony-web>.a.run.app"
```
Confirme manualmente na URL `.run.app`:
- [ ] Login + 2FA + tema Claro/Escuro (`ThemeToggleButton`) funcionando.
- [ ] Dashboard Hero (Saldo Bancário Unificado Open Finance + Comprometido) e gráficos Recharts carregando sem erro.
- [ ] Edição inline de lançamento sem micro-reload / scroll jump.
- [ ] Investimentos / Valuer B3 / Importador SINACOR / Exportação CSV e XLSX.
- [ ] `/health/diagnostics` exibindo todos os canais configurados (`true`).

---

## 2. Domínio Customizado & CDN Gratuita (Story 22.11)

### Opção 1 — URL `.run.app` direta (zero custo extra)
- Já possui HTTPS gerenciado pelo Google automaticamente.

### Opção 2 — Domínio próprio + Cloudflare CDN (Grátis — recomendado para paridade global de `_next/static/*`)
1. No GCP Console → **Cloud Run → Manage Custom Domains**, mapeie:
   - `app.seudominio.com` → `mony-web`
   - `api.seudominio.com` → `mony-api`
2. No Cloudflare DNS, aponte os registros `CNAME` com Proxy (nuvem laranja) ativado e SSL/TLS em **Full (strict)**.
3. Crie uma Cache Rule gratuita no Cloudflare para `/_next/static/*` com *Edge TTL = 1 year* (assets imutáveis do Next.js servidos na Edge globalmente, igual ou mais rápido que a Vercel).
4. Atualize as env vars de URL no `mony-api`:
   ```powershell
   gcloud run services update mony-api `
     --region=us-east1 `
     --update-env-vars="FRONTEND_URL=https://app.seudominio.com,BACKEND_URL=https://api.seudominio.com,CORS_ORIGINS=https://app.seudominio.com" `
     --project="<SEU_PROJECT_ID>" --quiet
   ```

---

## 3. Webhooks & Automação (Story 22.11)
- [ ] **Pluggy Open Finance**: atualizar URL de webhook no painel Pluggy para `https://<mony-api-final>/open-finance/pluggy/webhook`.
- [ ] **Cloud Scheduler**: confirmar pelo menos 1 execução verde (`HTTP 200`) de `mony-cron-daily` em **GCP Console → Cloud Scheduler**.
- [ ] **GitHub Actions CD**: copiar `infra/cloud-run/github-actions-deploy-cloud-run.yml` para `.github/workflows/deploy-cloud-run.yml` e cadastrar as 5 variáveis (`GCP_PROJECT_ID`, `GCP_REGION`, `GCP_AR_REPO`, `GCP_WIF_PROVIDER`, `GCP_DEPLOYER_SA`) em *Settings → Actions → Variables*.

---

## 4. Observabilidade, Orçamento & Desligamento da Vercel (Story 22.12)
- [ ] **Budget Alert (US\$ 1/mês)**: criar em *GCP Billing → Budgets & alerts* com notificação em 50%, 90% e 100%.
- [ ] **Alerta de Erros 5xx**: criar política no *Cloud Monitoring* para `run.googleapis.com/request_count` com `response_code_class = 5xx` > 5 em 5 minutos.
- [ ] **Evitar Cron duplicado**: assim que `mony-cron-daily` estiver confirmado no Cloud Scheduler, remover o bloco `crons` de `apps/api/vercel.json` (para não rodar `/cron/daily` duas vezes por dia).
- [ ] **Janela de Standby (48h)**: manter os projetos na Vercel ativos em standby por 48h.
  - **Plano de Rollback (< 2 min)**: reverter o DNS/Cloudflare e o webhook da Pluggy para `mony-kappa.vercel.app` / `mony-api-one.vercel.app` — como ambos usam o mesmo Supabase PostgreSQL, nenhum dado é perdido.
- [ ] Após 48h sem incidentes: pausar ou remover os projetos na Vercel.
