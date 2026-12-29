# EPIC-017: Mony — Visual Craft, Performance & Zero-Bug Polish (Waves 1–3)

**Status**: 🚧 IN PROGRESS (Onda 1 concluída ✅ · Onda 2 pronta para iniciar)  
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

## Onda 2 — Upgrade Visual das Telas Principais (Itens 19–33)

### Story 17.5: Sidebar Enxuta & Navegação
- [ ] Agrupar módulos avançados (`Valuer B3`, `IRPF & DARF`, `Simuladores`, `Casal, PJ & KM`) em seções retráteis na `DashboardNav.tsx` e destacar os 6 fluxos diários no topo.

### Story 17.6: Contas, Cartões & Pendências Visuais
- [ ] `accounts/page.tsx`: 3 faixas nítidas (Bancos Líquidos, Cartões Passivo, Investimentos) + Donut de alocação por banco.
- [ ] `cards/page.tsx`: cartões físicos estilizados em glassmorphism com bandeira, chip vetorial, arco de limite e selo de melhor dia de compra.
- [ ] `pendencias/page.tsx`: barra de confiança da IA por item + ilustração "Inbox Zero".

### Story 17.7: Cashflow, Calendário & Recorrentes
- [ ] `cashflow/page.tsx`: Heatmap anual colorido + gráfico Waterfall (Entradas → Fixas → Variáveis → Sobra).
- [ ] `calendar/page.tsx`: pontos por tipo de evento no grid + linha de saldo projetado dia a dia + drawer lateral.
- [ ] `recurring/page.tsx`: timeline visual de dias 1–31 + Donut de peso das fixas na renda.

### Story 17.8: Orçamentos (Budgets), Metas & Lançamentos
- [ ] `budgets/page.tsx`: anéis circulares por categoria + marcador do dia atual do mês + barras Planejado vs. Realizado.
- [ ] `goals/page.tsx`: ilustrações por tipo de meta + anel animado + projeção visual de conclusão.
- [ ] `lancamentos/page.tsx`: barra visual fixa Entradas vs. Saídas do filtro atual.

---

## Onda 3 — Investimentos, Valuer, IRPF, IA, Settings & Landing (Itens 34–50)

### Story 17.9: Investimentos, Valuer B3 & IRPF
- [ ] `investments/page.tsx`: modularizar em abas (`Visão Geral`, `Ativos`, `Proventos`, `Operações`) + Treemap + barras mensais de proventos.
- [ ] `valuer/page.tsx`: barra de Margem de Segurança inline + gráfico radar de indicadores.
- [ ] `tax/page.tsx`: medidor da faixa de isenção R$ 20k/mês + timeline de DARFs.

### Story 17.10: Dívidas, Simuladores & Relatórios
- [ ] `debts/page.tsx`: curva comparativa Bola de Neve vs. Avalanche + termômetro "livre de dívidas".
- [ ] `simulators/page.tsx`: sliders em tempo real com área Aportado vs. Juros.
- [ ] `reports/page.tsx` & `reports/annual/page.tsx`: fluxo visual de renda + comparativo mensal + cards de melhor/pior mês.

### Story 17.11: IA, Regras, Workspaces, Settings & Landing/Auth
- [ ] `ai-review/page.tsx`: cards de triagem com diff visual *Antes → Depois*.
- [ ] `insights/page.tsx`: Velocímetro Radial (0–100) + tendência do Health Score.
- [ ] `rules/page.tsx`: visualização de fluxo `SE → ENTÃO` com barra de matches.
- [ ] `workspaces/page.tsx`: Donut de divisão do casal + separação visual PF/PJ.
- [ ] `settings/*`: cards visuais de saúde Open Finance, abas em Integrações, live preview em Aparência, medidor de segurança em Perfil/2FA.
- [ ] `app/page.tsx` & `auth/*`: mockup interativo na landing + split-screen ilustrado no login/signup.
