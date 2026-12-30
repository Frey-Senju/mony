# EPIC-017: Mony — Visual Craft, Performance & Zero-Bug Polish (Waves 1–3)

**Status**: ✅ COMPLETED (Ondas 1, 2 e 3 concluídas)  
**Priority**: P0  
**Created**: 2026-12-29  
**Depends on**: PR #36 (Novo Dashboard Inicial + Open Finance Unificado + Fix CI)

## Overview

Elevar todas as 32 páginas do Mony para um padrão visual rico (gráficos, ilustrações, hierarquia limpa), **fluido e sem travamentos** (baixo custo de GPU/DOM, revalidação silenciosa sem pulo de scroll) e **zero bugs visuais ou de privacidade**.

---

## Onda 1 — Performance, GPU/FPS, Zero-Bug & Privacidade (Itens 1–18) ✅ CONCLUÍDA

### Story 17.1: Otimização de GPU, Backdrop Liquid Glass & CSS Global
- [x] Reduzir custo de compositor em `globals.css`: eliminar `blur(54px)` em 6 camadas gigantes animadas 24/7 sob `backdrop-filter: blur(24px)`, usar backdrop leve com GPU compositing limpo e remover `filter: hue-rotate()` animado em troca de rota.
- [x] Remover `<filter id="apple-liquid-refract">` não utilizado em `app/_theme/liquid-backdrop.tsx`.
- [x] Remover `main > * { animation: monyFadeInUp }` que causava micro-saltos em blocos condicionais.
- [x] Adicionar aliases `--text-primary`, `--text-secondary`, `--text-muted` em `globals.css` para corrigir contraste em `settings/connections/page.tsx` e demais telas.
- [x] Adicionar `minWidth={0}` nos `ResponsiveContainer` de `DashboardChartsShowcase.tsx` e `Charts.tsx`.

### Story 17.2: Eliminação Total de Scroll-Jump, Truncamento & Cache de Rede
- [x] Aplicar `hasLoadedRef` (revalidação silenciosa sem flash de skeleton) nas 7 páginas restantes: `ai-review`, `calendar`, `cashflow`, `reports/annual`, `tax`, `valuer` e `settings/profile`.
- [x] Corrigir truncamento de valores monetários em `calendar/page.tsx` e `SummaryCards.tsx`.
- [x] Cache curto (30s) no `fetchBadges` da `DashboardNav.tsx` para evitar rajadas de rede.

### Story 17.3: Performance da Planilha de Transações (`EditableSpreadsheetTable`)
- [x] Adicionar debounce (180ms) no campo de busca da planilha e de `lancamentos/page.tsx`.
- [x] Renderização paginada em blocos (60 linhas iniciais + botão "Mostrar mais" / "Ver todos") por seção em `EditableSpreadsheetTable.tsx` para nunca montar 1.000 `<tr>` simultâneos no DOM.

### Story 17.4: Primitivas Visuais Compartilhadas (`EmptyStateCard`)
- [x] Criar `components/ui/EmptyStateCard.tsx` com ilustração vetorial Liquid Glass, título, descrição e CTA opcional para padronizar estados vazios nas próximas ondas.

---

## Onda 2 — Upgrade Visual das Telas Principais (Itens 19–33) ✅ CONCLUÍDA

### Story 17.5: Sidebar Enxuta & Navegação
- [x] Agrupar módulos avançados (`Patrimônio & Futuro`, `Inteligência IA`) em seções retráteis na `DashboardNav.tsx` com persistência em `localStorage`, auto-expansão na rota ativa e badge consolidado quando recolhido.

### Story 17.6: Contas, Cartões & Primitivas Visuais
- [x] `accounts/page.tsx`: 3 faixas nítidas (Dinheiro nos Bancos Líquido, Cartões de Crédito Passivo, Investimentos) integradas ao painel consolidado.
- [x] `cards/page.tsx`: chip EMV metálico vetorial (`CardChipSvg`) + anel circular de uso de limite (`CircularProgressRing`) diretamente nos cartões glassmorphism.

### Story 17.7: Cashflow, Calendário & Recorrentes
- [x] `cashflow/page.tsx`: Heatmap Anual (12 meses) interativo com cores de saldo e clique para abrir o mês.
- [x] `calendar/page.tsx`: pontos coloridos por tipo de evento (fatura, dividendo, recorrente) dentro de cada dia do grid.
- [x] `recurring/page.tsx`: linha do tempo visual de concentração de vencimentos (dias 1–31) com destaque do dia atual e `money-value` nos KPIs.

### Story 17.8: Orçamentos (Budgets), Metas (Goals) & Lançamentos
- [x] `BudgetCard.tsx`: anel circular de progresso (`CircularProgressRing`) + marcador visual do dia atual do mês na barra.
- [x] `GoalCard.tsx`: anel circular de progresso integrado ao cabeçalho de cada meta.
- [x] `lancamentos/page.tsx`: barra visual proporcional Entradas vs. Saídas integrada ao resumo do mês.

---

## Onda 3 — Investimentos, Valuer, IRPF, IA, Settings & Landing (Itens 34–50) ✅ CONCLUÍDA

### Story 17.9: Investimentos, Valuer B3 & IRPF
- [x] `investments/page.tsx`: Mapa proporcional de posições (Treemap) clicável para o Valuer + `minWidth={0}` nos gráficos.
- [x] `valuer/page.tsx`: faixa de oportunidade com `CircularProgressRing` + barra inline de Margem de Segurança em cada ativo.
- [x] `tax/page.tsx`: medidor ao vivo da faixa de isenção R$ 20k/mês (ou R$ 35k cripto) + timeline anual de DARFs (Jan–Dez).

### Story 17.10: Dívidas, Simuladores & Relatórios
- [x] `debts/page.tsx`: comparativo visual Avalanche vs. Bola de Neve + termômetro Livre de Dívidas + `minWidth={0}`.
- [x] `simulators/page.tsx`: sliders em tempo real para Capital Inicial, Taxa, Aporte Mensal e Horizonte + `minWidth={0}`.
- [x] `reports/page.tsx` & `reports/annual/page.tsx`: barra visual de fluxo da renda + faixa mensal de taxa de economia (12 meses) com destaque de melhor/pior mês.

### Story 17.11: IA, Regras, Workspaces, Settings & Landing/Auth
- [x] `ai-review/page.tsx`: cards de triagem com barra de confiança, diff visual *Antes → Depois* e `EmptyStateCard`.
- [x] `insights/page.tsx`: Velocímetro Radial (`CircularProgressRing` 0–100) do Mony Health Score.
- [x] `rules/page.tsx`: visualização de fluxo `SE → ENTÃO` com barra proporcional de matches.
- [x] `workspaces/page.tsx`: barra proporcional colorida de divisão do casal/família.
- [x] `settings/profile` & `settings/appearance`: medidor circular de proteção da conta (2FA/Email/Telefone) e pré-visualização ao vivo do tema Liquid Glass.
- [x] `app/page.tsx` & `auth/login`: mockup visual do novo Dashboard unificado na landing e mini-preview glass no split-screen de login.
