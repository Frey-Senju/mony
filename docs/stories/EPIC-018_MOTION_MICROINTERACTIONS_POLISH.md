# EPIC-018: Mony — Motion, Micro-Interações & Polish Avançado (Ondas 1–3)

**Status**: ✅ COMPLETED (Ondas 1, 2 e 3 concluídas)  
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

## Onda 2 — Operação Diária, Cartões, Pendências, Fluxo, Calendário, Orçamentos & Metas (Itens 19–32) ✅ CONCLUÍDA

### Story 18.5: Lançamentos, Cartões, Contas & Pendências
- [x] `lancamentos/page.tsx`: chips rápidos das top 5 categorias clicáveis com contagem em tempo real.
- [x] `cards/page.tsx`: elevação suave no hover + timeline visual do ciclo da fatura (`Fechamento → Hoje → Vencimento`).
- [x] `accounts/page.tsx`: hover lift suave nos cards de conta.
- [x] `pendencias/page.tsx` / `OpenFinanceApprovalAndClean`: estado de celebração "Inbox Zero · Tudo conciliado!" com `EmptyStateCard`.

### Story 18.6: Fluxo de Caixa, Calendário, Recorrentes, Orçamentos & Metas
- [x] `calendar/page.tsx`: `minWidth={0}` na curva projetada + transição suave (`mony-month-fade`) no painel lateral de eventos ao alternar entre dias.
- [x] `recurring/page.tsx`: indicador pulsante (`mony-live-ping`) no dia de hoje na linha do tempo 1–31.
- [x] `BudgetCard.tsx` & `GoalCard.tsx`: pulso suave em budgets estourados (> 100%) + hover lift; celebração animada (`mony-check-pop`) no troféu ao atingir 100% de uma meta.

---

## Onda 3 — Investimentos, Valuer, IRPF, Dívidas, Simuladores, Relatórios, IA, Settings & Landing/Auth (Itens 33–50) ✅ CONCLUÍDA

### Story 18.7: Investimentos, Valuer B3 & IRPF
- [x] `investments/page.tsx`: elevação suave nos blocos do Treemap (`hover:-translate-y-0.5 hover:shadow-md`).
- [x] `valuer/page.tsx`: ordenação interativa clicável nas colunas (`Score`, `Margem`, `DY 12m`, `ROE`) + animação pop (`mony-check-pop`) na estrela de Watchlist.
- [x] `tax/page.tsx`: feedback animado "Copiado!" com ícone `CheckCircle2` temporário em cada ficha de Bens e Direitos.

### Story 18.8: Simuladores & Relatório Anual
- [x] `simulators/page.tsx`: destaque automático do **Ponto de Virada (Juros > Aporte)** na curva de juros compostos.
- [x] `reports/annual/page.tsx`: mini-cards clicáveis de taxa de economia navegando direto para os relatórios mensais com hover lift.

### Story 18.9: Regras, Perfil & Landing
- [x] `rules/page.tsx`: destaque ao vivo em esmeralda na regra correspondente quando o usuário digita uma descrição no testador de regras.
- [x] `settings/profile/page.tsx`: medidor de força de senha em tempo real (3 níveis: Fraca / Média / Forte).
- [x] `app/page.tsx`: tabs interativas no mockup do Dashboard da Landing (*Bancos · Cartões · Investimentos*) com transição `mony-month-fade`.
