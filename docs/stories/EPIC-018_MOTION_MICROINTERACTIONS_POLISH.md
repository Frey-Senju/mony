# EPIC-018: Mony — Motion, Micro-Interações & Polish Avançado (Ondas 1–3)

**Status**: 🚧 IN PROGRESS (Onda 1 concluída ✅ · Onda 2 pronta para iniciar)  
**Priority**: P0  
**Created**: 2026-12-29  
**Depends on**: EPIC-017 (Ondas 1–3 concluídas na PR #36)

## Overview

Elevar a fluidez comportamental e o refinamento tátil de todas as 32 páginas do Mony usando **exclusivamente animações GPU-friendly (60 FPS)** (`transform`, `opacity`, `stroke-dashoffset`), respeitando `prefers-reduced-motion` e a configuração de movimento do usuário (`data-motion="spring" | "subtle" | "off"`), sem causar pulos de scroll ou regressões de privacidade (`money-value`).

---

## Onda 1 — Motor Global de Motion 60 FPS, Dashboard & Planilha em Tempo Real (Itens 1–18) ✅ CONCLUÍDA

### Story 18.1: Física Global, Botões Táteis, Shimmer & Privacidade Suave (`globals.css`)
- [x] Feedback tátil em `.liquid-btn:active` (`scale(0.975)` em 110ms) + transições suaves.
- [x] Keyframes GPU-friendly para entrada de modais (`monyModalIn`), backdrop (`monyBackdropIn`), slide-in de toasts (`monyToastIn`), barra regressiva (`monyToastProgress`), flash de salvamento em linha (`monyRowSaved`), pulse ao vivo (`monyLivePing`), shimmer leve (`monyShimmer`) e hover float (`mony-hover-float`).
- [x] Transição suave (`180ms`) no Modo Privacidade (`Shift+P`) em `.money-value` + respeito total a `data-motion="off"` e `prefers-reduced-motion: reduce`.

### Story 18.2: Primitivas Animadas (`AnimatedNumber` & `CircularProgressRing`)
- [x] Criado `AnimatedNumber` (interpolação `requestAnimationFrame` de 320ms `easeOutCubic`, seguro para SSR/testes e com fallback instantâneo quando `motion=off` ou `prefers-reduced-motion`).
- [x] `CircularProgressRing` com transição suave de `stroke-dashoffset`.

### Story 18.3: Feedback de Sistema (`ToastProvider` & `ConfirmDialog`)
- [x] `ToastProvider`: animação slide-in elástica (`mony-toast-in`) + barra fina de progresso regressiva (`mony-toast-progress`) com pausa no hover.
- [x] `ConfirmDialog`: fade suave no backdrop (`mony-backdrop-in`) + entrada spring (`mony-modal-in`).

### Story 18.4: Micro-Interações no Dashboard Hero, Mobile & Planilha em Tempo Real
- [x] `DashboardHero` & `MobileHome`: contadores `AnimatedNumber` nos KPIs principais, pulso discreto (`mony-live-ping`) no badge "Open Finance Live", flutuação sutil no hover das ilustrações vetoriais (`mony-hover-float`) e tooltip interativo na barra multi-banco.
- [x] `EditableSpreadsheetTable`: flash esmeralda suave (`mony-row-saved`) na linha recém-editada confirmando salvamento instantâneo sem recarregar.

---

## Onda 2 — Operação Diária, Cartões, Pendências, Fluxo, Calendário, Orçamentos & Metas (Itens 19–32)

### Story 18.5: Lançamentos, Cartões, Contas & Pendências
- [ ] `lancamentos/page.tsx`: chips rápidos das top 5 categorias clicáveis + transição suave na barra Entradas × Saídas.
- [ ] `cards/page.tsx`: efeito tilt 3D sutil (máx. 4°) + timeline visual do ciclo da fatura (`Fechamento → Hoje → Vencimento` + badge "Melhor dia de compra").
- [ ] `accounts/page.tsx`: hover rápido "Ver extrato" e status de sincronização animado.
- [ ] `pendencias/page.tsx` / `OpenFinanceApprovalAndClean`: slide-out ao aprovar/ignorar lançamento + estado de celebração "Inbox Zero".

### Story 18.6: Fluxo de Caixa, Calendário, Recorrentes, Orçamentos & Metas
- [ ] `cashflow/page.tsx`: linha de referência `R$ 0` destacada + highlight animado no mês clicado do Heatmap Anual.
- [ ] `calendar/page.tsx`: transição suave no painel lateral de eventos ao alternar entre dias.
- [ ] `recurring/page.tsx`: indicador pulsante no dia de hoje na linha do tempo 1–31 + clique no dia para filtrar contas daquela data.
- [ ] `BudgetCard.tsx` & `GoalCard.tsx`: pulso suave em budgets estourados (> 100%) + dica de gasto diário restante; celebração leve ao atingir 100% de uma meta + pílula "quanto falta por mês".

---

## Onda 3 — Investimentos, Valuer, IRPF, Dívidas, Simuladores, Relatórios, IA, Settings & Landing/Auth (Itens 33–50)

### Story 18.7: Investimentos, Valuer B3 & IRPF
- [ ] `investments/page.tsx`: elevação suave nos blocos do Treemap + flash de atualização de cotações B3.
- [ ] `valuer/page.tsx`: ordenação interativa clicável nas colunas (`Score`, `Margem`, `DY 12m`, `P/L`, `ROE`) + animação "pop" na estrela de Watchlist.
- [ ] `tax/page.tsx`: feedback animado "Copiado!" com ícone `Check` temporário em cada ficha de Bens e Direitos.

### Story 18.8: Dívidas, Simuladores, Relatórios & Workspaces
- [ ] `debts/page.tsx`: badge flutuante dinâmico sobre o slider de aporte extra ("−X meses").
- [ ] `simulators/page.tsx`: destaque automático do ponto de virada **"Juros > Aporte"** na curva de juros compostos.
- [ ] `reports/page.tsx` & `reports/annual/page.tsx`: mini-cards clicáveis do Relatório Anual navegando direto para o mês correspondente.
- [ ] `workspaces/page.tsx`: transição de confirmação "Tudo quitado neste mês" após acerto do casal.

### Story 18.9: Revisão IA, Insights, Regras, Settings, Landing & Auth
- [ ] `ai-review/page.tsx`: barra de progresso *"X de Y revisados"* + saída suave do card ao aplicar/dispensar.
- [ ] `insights/page.tsx`: preenchimento em cascata rápida nos pilares do Health Score.
- [ ] `rules/page.tsx`: campo instantâneo **"Testar Regra"** que acende em verde a regra correspondente à descrição digitada.
- [ ] `settings/profile`, `settings/appearance`, `settings/connections` & `settings/integrations`: medidor de força de senha em tempo real e feedback visual imediato nos testes de integração.
- [ ] `app/page.tsx` & `auth/*`: tabs interativas no mockup do Dashboard da Landing (*Bancos · Cartões · Investimentos*) + feedback shake suave em erro de 2FA/login e medidor de força de senha no signup.
