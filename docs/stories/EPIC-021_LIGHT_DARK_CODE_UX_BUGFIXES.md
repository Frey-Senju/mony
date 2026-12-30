# EPIC-021: Mony — Bug-Fix Total: Modo Claro, Modo Escuro, Código & UX (100 Correções · Ondas 1–4)

**Status**: ✅ COMPLETED (Ondas 1–4 concluídas)  
**Priority**: P0  
**Created**: 2026-12-30  
**Branch**: `fix/epic-021-light-dark-code-ux-bugfixes`

## Overview

Corrigir todos os 100 bugs e falhas de contraste (Light & Dark Mode), acessibilidade, Recharts, formulários, fuso horário e código capturados na auditoria completa de produção (`mony-kappa.vercel.app`) e varredura estática das 32 páginas e 60+ componentes.

---

## Onda 1 — Bugs Críticos de Light/Dark Mode, Produção & Recharts (Itens 1–35) ✅

### Story 21.1: Contraste Global Light/Dark, `<select>` Dark & Toggle Público
- [x] Reforçar borda e placeholder de `.liquid-input` no Modo Claro (`globals.css`) para delimitação nítida sobre `.glass-panel`.
- [x] Corrigir `<select><option>` no Dark Mode Windows (`:root[data-theme="dark"] select option`) em `globals.css`.
- [x] Criar `components/ui/ThemeToggleButton.tsx` (Sol/Lua Liquid Glass ligado ao `useAppearance()`) e expor nas rotas públicas (`/`, `/auth/login`, `/auth/signup`, `/auth/forgot-password`, `/auth/verify-2fa`, `/privacy`, `/terms`).

### Story 21.2: Bugs Críticos da Produção Ao Vivo (`/auth/verify-2fa`, Mobile Login & Landing)
- [x] Corrigir `/auth/verify-2fa` (`TwoFASetup.tsx`): exibir aviso amigável + botão `"Ir para Login"` quando não houver sessão autenticada (eliminando o no-op silencioso no botão `"Começar"`).
- [x] Adicionar links `Termos` e `Privacidade` no mobile em `auth/login/page.tsx`.
- [x] Corrigir quebra de 2 linhas na pílula `"Open Finance Live"` e nos links do rodapé mobile em `app/page.tsx`.

### Story 21.3: Recharts Dark Tooltips, `minWidth={0}` & Contraste `dark:text-*`
- [x] Adicionar `minWidth={0}` nos `ResponsiveContainer` restantes e `contentStyle` escuro consistente nos `<Tooltip>` do Recharts (`DashboardChartsShowcase`, `TrendChart`, `CategoryBreakdownChart`, `ReportsAnalyticsPro`, `FireAndInstallmentSimulators`, `WhatIfAISimulator`, `DailyCashflowForecastPanel`, `NetWorthHistoryPanel`, `InvestmentsProPanels`, `AssetDossierModal`, `BacktestAndHeatmapPanels`, `calendar`, `debts`, `reports/annual`, `investments`).
- [x] Corrigir `dark:text-*` faltantes em `linked-account-card.tsx`, `SpreadsheetImporterTab.tsx`, `SinacorNoteImporterModal.tsx`, `InvestmentsProPanels.tsx` e `OpenFinanceApprovalAndClean.tsx`.

---

## Onda 2 — Bugs de Código, Modais, Privacidade & Acessibilidade (Itens 36–60) ✅

### Story 21.4: Botões, Modais, `window.prompt` & `money-value`
- [x] Substituir `window.prompt()` em `VoiceQuickEntryButton.tsx` por modal Liquid Glass inline com chips de exemplo e suporte a `Escape`.
- [x] Adicionar `type="button"` explícito em todos os botões não-submit restantes (`institution-card.tsx`, `linked-account-card.tsx`, `BudgetFormModal.tsx`, `GoalFormModal.tsx`, `disconnect-modal.tsx`).
- [x] Adicionar `money-value` em valores monetários desprotegidos de `simulators/page.tsx`, `cashflow/page.tsx`, `SinacorNoteImporterModal.tsx` e `InvestmentsProPanels.tsx`.
- [x] Padronizar `BudgetFormModal`, `GoalFormModal`, `DepositModal`, `disconnect-modal` e `TransferAndReconcileModals` com `.glass-modal`, `Escape` e `aria-label` nos botões de fechar.

---

## Onda 3 — Race Conditions, Fuso Horário, Debounce & Fluxos por Página (Itens 61–85) ✅

### Story 21.5: Estabilidade de Rede, Datas Locais & Mobile Overlap
- [x] Corrigir bug de data UTC (`toISOString().slice(0, 10)`) após 21h no Brasil via helper `utils/date.ts` (`localDateISO`) em `TransferAndReconcileModals`, `DailyCashflowForecastPanel`, `CommandPalette`, `Next7DaysWidget` e `reports/page.tsx`.
- [x] Adicionar debounce (200ms) no slider `extraMonthly` de `debts/page.tsx`.
- [x] Corrigir z-index/posição de `BulkActions.tsx` no mobile (`bottom-20 lg:bottom-4 z-50`) para nunca cobrir a barra inferior mobile.
- [x] Passar e ler `?year=YYYY&month=MM` ao clicar nos mini-cards do Relatório Anual para abrir o mês exato em `reports/page.tsx`.
- [x] Resetar `bankFilter` automaticamente em `OpenFinanceApprovalAndClean.tsx` quando o banco filtrado zerar.

---

## Onda 4 — Performance, Shimmer, PWA & Limpeza de CI/E2E (Itens 86–100) ✅

### Story 21.6: Shimmer, Sincronização entre Abas & Meta Theme-Color
- [x] Substituir `animate-pulse` por `.mony-shimmer` nos skeletons principais (`DashboardHero`, `DashboardChartsShowcase`, `loading.tsx`, `SummaryCards`).
- [x] Sincronizar tema Claro/Escuro entre múltiplas abas (`storage` event) e atualizar `<meta name="theme-color">` dinamicamente em `app/_theme/provider.tsx`.
- [x] Adicionar `prefetch={false}` nos links secundários da `DashboardNav` para reduzir tráfego de pré-carregamento no login.
