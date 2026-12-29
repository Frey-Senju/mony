# EPIC-019: Mony — Excelência em UX, Fluxo & Design Visual (100 Melhorias · Ondas 1–4)

**Status**: ✅ COMPLETED (Ondas 1, 2, 3 e 4 concluídas)  
**Priority**: P0  
**Created**: 2026-12-29  
**Depends on**: EPIC-017 & EPIC-018 (concluídos na PR #36)

## Overview

Transformar os 100 achados da auditoria completa (incluindo os testes ao vivo no preview do Vercel em desktop `1280×800` e mobile `390×844`) em entregas incrementais de alto impacto visual, acessibilidade WCAG AA, zero bugs e 100% em PT-BR.

---

## Onda 1 — Correções do Teste ao Vivo, Auth 100% PT-BR, Landing Mobile & UX Global (Itens 1–24) ✅ CONCLUÍDA

### Story 19.1: Auth 100% PT-BR, Força de Senha & Feedback Visual
- [x] Traduzidas 100% das labels, botões, links e mensagens de validação em `LoginForm.tsx`, `SignupForm.tsx` e `ForgotPasswordForm.tsx` para PT-BR consistente (corrigindo a mistura PT-BR/EN encontrada no teste ao vivo).
- [x] Medidor visual de força de senha em tempo real verificado no `SignupForm.tsx` + `apps/web/__tests__/auth.test.tsx` 100% atualizado e verde.

### Story 19.2: Landing Mobile (`390px`) Sem Quebra de Botões & Tabs
- [x] Corrigido o botão `"Criar Conta Grátis"` na navbar mobile (`app/page.tsx`) com `whitespace-nowrap` e rótulo compacto (`Criar conta` no `< sm`) alinhado perfeitamente com `"Entrar"`.
- [x] Corrigidas as 3 tabs do mockup do Hero (`app/page.tsx`) com rótulos compactos no mobile (`🏦 Bancos`, `💳 Cartões`, `📈 B3`) e `whitespace-nowrap` sem quebra em múltiplas linhas.

### Story 19.3: `ErrorStateCard` & Foco WCAG AA
- [x] Criado `components/ui/ErrorStateCard.tsx` com ação de tentar novamente padronizada.
- [x] Reforçado anel `focus-visible` consistente com `var(--accent)` em `globals.css` (e confirmado `ShortcutsHelpModal` nativo já ativo na `DashboardNav.tsx`).

---

## Onda 2 — Dashboard Interativo, Planilha & Modais Inteligentes (Itens 25–46) ✅ CONCLUÍDA

### Story 19.4: Dashboard Hero & Widgets Acionáveis
- [x] Drill-down clicável com micro-seta animada em "Comprometido" no `DashboardHero.tsx` (Faturas de Cartão → `/dashboard/cards`, Contas Fixas → `/dashboard/recurring`).
- [x] Cards do `Next7DaysWidget.tsx` transformados em links acionáveis direto para o módulo correspondente (Cartões, Investimentos ou Recorrentes).

### Story 19.5: Planilha & Modais de Transação
- [x] Barra flutuante inferior de ações em lote (`BulkActions.tsx`) com entrada spring animada (`mony-modal-in`).
- [x] `TransactionModal.tsx` com cabeçalho semântico colorido (Receita esmeralda / Despesa rosa) + badge de tipo e backdrop animado (`mony-backdrop-in`).

---

## Onda 3 — Contas, Cartões, Pendências, Fluxo, Calendário, Orçamentos & Metas (Itens 47–68) ✅ CONCLUÍDA

### Story 19.6: Bancos & Pendências
- [x] `accounts/page.tsx`: detecção automática de cores oficiais dos principais bancos brasileiros (Nubank, Itaú, Inter, BTG, Santander, Bradesco, C6, XP, Caixa, BB) ao criar conta.
- [x] `OpenFinanceApprovalAndClean.tsx`: chips rápidos de filtro por banco na Fila de Pendências quando há múltiplos bancos.

### Story 19.7: Calendário & Recorrentes
- [x] `recurring/page.tsx`: barras clicáveis nos dias 1–31 da linha do tempo filtrando a lista de recorrências por dia de vencimento + pílula "Limpar filtro".
- [x] `calendar/page.tsx`: ação rápida "+ Lançar neste dia" diretamente no drawer do dia selecionado.

---

## Onda 4 — Investimentos, Valuer, IRPF, Dívidas, Simuladores, Relatórios, IA & PWA (Itens 69–100) ✅ CONCLUÍDA

### Story 19.8: Investimentos & IRPF
- [x] `investments/page.tsx`: legenda da Alocação por Classe clicável filtrando instantaneamente a tabela de ativos por classe.
- [x] `tax/page.tsx`: checklist interativo de declaração IRPF salvo por ano em `localStorage` com barra de progresso em tempo real.

### Story 19.9: Workspaces & Mony IA Contextual
- [x] `workspaces/page.tsx`: botão "Copiar para WhatsApp" no card de Acerto Automático de Contas do casal.
- [x] `MonyAIDrawer.tsx`: prompts contextuais expandidos para `/dashboard/valuer`, `/dashboard/tax` e `/dashboard/workspaces`.
