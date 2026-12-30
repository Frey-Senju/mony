# EPIC-020: Mony — Design Craft, Ergonomia Mobile & Data Storytelling (100 Melhorias · Ondas 1–4)

**Status**: 🚧 IN PROGRESS (Ondas 1, 2 e 3 concluídas ✅ · Onda 4 pronta para iniciar)  
**Priority**: P0  
**Created**: 2026-12-29  
**Depends on**: EPIC-017, EPIC-018 & EPIC-019 (concluídos na PR #36)

## Overview

Endereçar todos os achados da 2ª rodada de testes ao vivo no deploy `892b239` e elevar o acabamento visual, ergonomia touch mobile (`≥ 44px`), acessibilidade e storytelling de dados em todo o Mony.

---

## Onda 1 — Correções do Teste ao Vivo (`892b239`) & Ergonomia Mobile (Itens 1–12) ✅ CONCLUÍDA

### Story 20.1: 2FA 100% PT-BR & CTA Primário Liquid Glass
- [x] Traduzidos 100% de `TwoFASetup.tsx` e `auth/verify-2fa/page.tsx` para PT-BR (`Ativar Autenticação em Dois Fatores (2FA)`, `Começar`, `Ativar 2FA`, instruções de QR Code e códigos de recuperação com botão copiar).
- [x] Substituído o botão cinza apagado por `.liquid-btn liquid-btn-primary` com alto contraste e `apps/web/__tests__/auth.test.tsx` alinhado.

### Story 20.2: Limpeza Imediata de Erros & Alvos de Toque Mobile em Auth
- [x] Limpeza imediata do erro de validação do campo no `onChange` em `LoginForm.tsx`, `SignupForm.tsx` e `ForgotPasswordForm.tsx`.
- [x] Expandida área de toque do botão de mostrar/ocultar senha (`min-w-[44px] min-h-[44px]`) e do `<label>` + checkbox (`h-5 w-5`) de Termos.

### Story 20.3: `<title>` Limpo em Privacidade/Termos & Ergonomia da Landing Mobile
- [x] Removido `· Mony` duplicado no `metadata.title` de `privacy/page.tsx` e `terms/page.tsx`.
- [x] Elevada altura tátil das tabs do Hero Mockup no mobile (`min-h-[38px]`) e aplicado `transition-colors duration-150` em `app/page.tsx`.

---

## Onda 2 — Identidade Visual, Ilustrações, Storytelling & Planilha (Itens 13–50) ✅ CONCLUÍDA

### Story 20.4: Acabamento Liquid Glass & Storytelling no Dashboard
- [x] Proteção contra hover preso em telas touch (`@media (hover: none)`) em `globals.css`.
- [x] Botão `?` interativo no `DashboardHero.tsx` explicando a fórmula transparente `Bancos − Comprometido = Livre`.

### Story 20.5: Lançamentos Inteligentes
- [x] Totalizador dinâmico dos lançamentos filtrados (`X filtrado(s) · Total R$ Y`) com ação 1-clique "Limpar" em `lancamentos/page.tsx`.

---

## Onda 3 — Contas, Cartões, Pendências, Fluxo, Calendário, Orçamentos & Metas (Itens 51–74) ✅ CONCLUÍDA

### Story 20.6 & 20.7: Projeção de Orçamento, Checkpoints de Metas & Destaque de Hoje
- [x] `BudgetCard.tsx`: projeção em tempo real *"No ritmo atual: R$ X até o fim do mês"* com semântica verde/rosa.
- [x] `GoalCard.tsx`: marcos sutis de progresso (`25% / 50% / 75%`) na barra da meta.
- [x] `calendar/page.tsx`: badge `"Hoje"` destacado na célula da data atual no grid mensal.

---

## Onda 4 — Investimentos, Valuer, IRPF, Dívidas, Simuladores, Relatórios, IA & PWA (Itens 75–100)

### Story 20.8: Investimentos, Valuer B3 & IRPF
- [ ] Filtro 1-clique *"Apenas abaixo do Preço Teto"* no Valuer + aviso de concentração > 15% por ativo em Investimentos + linha de referência R$ 20k no IRPF.

### Story 20.9: Simuladores, Relatórios, IA & Aparência
- [ ] Presets de meta 1-clique (`R$ 100k`, `R$ 500k`, `R$ 1M`) nos Simuladores + miniaturas visuais de gradientes nos Wallpapers em `settings/appearance` + etapas visuais de análise no `MonyAIDrawer`.
