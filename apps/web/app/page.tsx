'use client'

import { useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import {
  ArrowRight,
  Sparkles,
  Landmark,
  Radar,
  ShieldCheck,
  Users,
  Mic,
  TrendingUp,
  CheckCircle2,
  Plug,
  FileSpreadsheet,
  Calculator,
  ChevronDown,
} from 'lucide-react'
import { useAuth } from '@/stores/auth/useAuth'
import { MonyLogo } from '@/components/brand/MonyLogo'
import { ThemeToggleButton } from '@/components/ui/ThemeToggleButton'

const FEATURES = [
  {
    icon: Landmark,
    title: 'Open Finance + CSV/OFX Instantâneo',
    desc: 'Conecte 100+ bancos via Open Finance somente leitura ou arraste extratos CSV/OFX com anti-duplicata automático.',
  },
  {
    icon: Sparkles,
    title: 'Mony IA Agente, Voz & Servidor MCP',
    desc: 'Execute ações em português no chat, fale no microfone, use WhatsApp/Telegram ou conecte Claude, ChatGPT e Cursor via MCP.',
  },
  {
    icon: Radar,
    title: 'Mony Valuer · Preço Teto & B3',
    desc: 'Bazin, Graham, Gordon, 5 Radares B3 & BDRs, Mata-Mata até 12 ativos, Análise Técnica (MM/RSI), Bola de Neve e Alertas.',
  },
  {
    icon: FileSpreadsheet,
    title: 'IRPF, DARF 6015 & Notas SINACOR',
    desc: 'Importe notas de corretagem PDF (XP, BTG, Clear, Inter), calcule preço médio com taxas rateadas, DARF com isenção de R$ 20k e Bens e Direitos.',
  },
  {
    icon: Users,
    title: 'Modo Casal, PJ/MEI (DRE) & KM',
    desc: 'Divisão de contas 50/50 ou proporcional à renda, DRE gerencial automático e relatórios corporativos de reembolso & quilometragem.',
  },
  {
    icon: ShieldCheck,
    title: 'Apple Liquid Glass + Privacidade LGPD',
    desc: 'Modo Privacidade instantâneo (Shift+P), 2FA TOTP nativo, Web Push, backup JSON/Excel em 1 clique e criptografia ponta a ponta.',
  },
]

const FAQS = [
  {
    q: 'O Open Finance do Mony tem acesso para movimentar minha conta?',
    a: 'Nunca. Toda conexão Open Finance é 100% somente leitura, regulamentada pelo Banco Central, usada exclusivamente para sincronizar saldos, extratos e faturas sem digitação manual.',
  },
  {
    q: 'Como funciona a apuração de IRPF, DARF e leitura de notas SINACOR?',
    a: 'Basta enviar o PDF da nota de corretagem (XP, BTG, Clear, Rico, Inter, Itaú) ou o extrato da Área do Investidor B3. O Mony rateia emolumentos no preço médio, verifica a isenção mensal de R$ 20 mil em ações e gera os textos prontos para copiar em Bens e Direitos e Rendimentos Isentos.',
  },
  {
    q: 'O que é o Mony Valuer para ações, FIIs e BDRs?',
    a: 'É a suíte fundamentalista integrada que calcula Preço-Teto por Décio Bazin, Benjamin Graham e Modelo de Gordon, compara até 12 ativos no Mata-Mata, simula o Magic Number de FIIs e avisa quando um ativo da sua Watchlist cai abaixo do teto.',
  },
  {
    q: 'Posso usar tanto para finanças do casal quanto para meu CNPJ / MEI?',
    a: 'Sim! Em Workspaces você cria espaços compartilhados com divisão igualitária (50/50) ou proporcional à renda de cada pessoa, além de contar com DRE Gerencial de 12 meses para PJ/MEI e controle de reembolsos por KM.',
  },
  {
    q: 'Como conecto o Claude, ChatGPT ou Google Agenda ao Mony?',
    a: 'Em Configurações → Integrações você gera uma API Key pessoal para adicionar o Servidor MCP nativo do Mony no Claude/Cursor e assina o link .ics das suas faturas e vencimentos direto no Google Calendar ou Apple Calendar.',
  },
]

function brl(v: number): string {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 }).format(v || 0)
}

export default function Home() {
  const router = useRouter()
  const { isAuthenticated, loading } = useAuth()

  // Interactive Wealth & Passive Income Preview Calculator on Landing Page
  const [monthlySave, setMonthlySave] = useState(1500)
  const [years, setYears] = useState(10)
  const [annualYield, setAnnualYield] = useState(11)
  const [openFaq, setOpenFaq] = useState<number | null>(0)
  const [heroPreviewTab, setHeroPreviewTab] = useState<'bancos' | 'cartoes' | 'invest'>('bancos')

  useEffect(() => {
    if (!loading && isAuthenticated) {
      router.replace('/dashboard')
    }
  }, [isAuthenticated, loading, router])

  const sim = useMemo(() => {
    const r = Math.pow(1 + annualYield / 100, 1 / 12) - 1
    const n = years * 12
    const fv = r > 0 ? monthlySave * ((Math.pow(1 + r, n) - 1) / r) : monthlySave * n
    const invested = monthlySave * n
    const passiveMonthly = fv * 0.008 // ~9.6% a.a. tax-free dividends
    return { fv, invested, interest: Math.max(0, fv - invested), passiveMonthly }
  }, [monthlySave, years, annualYield])

  if (loading || isAuthenticated) {
    return (
      <main className="min-h-screen flex flex-col items-center justify-center p-6">
        <div className="glass-panel px-10 py-8 flex flex-col items-center gap-4 text-center">
          <MonyLogo size="lg" showWordmark />
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Carregando seu espaço financeiro...
          </p>
          <div className="w-36 h-1 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden">
            <div className="h-full w-1/2 rounded-full bg-blue-600 animate-pulse" />
          </div>
        </div>
      </main>
    )
  }

  const jsonLd = {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'SoftwareApplication',
        name: 'Mony',
        applicationCategory: 'FinanceApplication',
        operatingSystem: 'Web, iOS, Android',
        url: 'https://mony-kappa.vercel.app',
        description:
          'Gestão financeira inteligente com Open Finance, Mony IA por Voz e MCP, Valuer B3, leitor SINACOR, IRPF & DARF automático, Modo Casal e DRE PJ/MEI.',
        offers: {
          '@type': 'Offer',
          price: '0',
          priceCurrency: 'BRL',
        },
      },
      {
        '@type': 'FAQPage',
        mainEntity: FAQS.map((f) => ({
          '@type': 'Question',
          name: f.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: f.a,
          },
        })),
      },
    ],
  }

  return (
    <main id="main-content" className="min-h-screen px-4 sm:px-6 lg:px-8 py-6 sm:py-10">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <div className="max-w-6xl mx-auto space-y-12">
        {/* Top Navbar */}
        <nav className="glass-panel px-5 py-3.5 flex items-center justify-between gap-4">
          <Link href="/" className="inline-flex">
            <MonyLogo size="md" showWordmark />
          </Link>
          <div className="flex items-center gap-2 shrink-0">
            <ThemeToggleButton />
            <Link
              href="/auth/login"
              className="liquid-btn liquid-btn-glass px-3.5 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold whitespace-nowrap"
            >
              Entrar
            </Link>
            <Link
              href="/auth/signup"
              className="liquid-btn liquid-btn-primary px-3.5 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <span className="sm:hidden">Criar conta</span>
              <span className="hidden sm:inline">Criar Conta Grátis</span>
              <ArrowRight className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" />
            </Link>
          </div>
        </nav>

        {/* Hero Section */}
        <section className="glass-panel p-8 sm:p-12 text-center space-y-6 bg-gradient-to-br from-blue-500/12 via-indigo-500/8 to-emerald-500/10">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-bold bg-white/70 dark:bg-white/10 border border-white/60 dark:border-white/15 text-blue-700 dark:text-blue-300">
            <Sparkles className="w-3.5 h-3.5" />
            Open Finance · Mony IA + Voz + MCP · Valuer B3 · IRPF &amp; SINACOR · Casal &amp; PJ
          </div>

          <h1 className="text-3xl sm:text-5xl font-extrabold text-slate-900 dark:text-white tracking-tight max-w-3xl mx-auto leading-tight">
            Todas as suas finanças, investimentos e IRPF com clareza absoluta.
          </h1>

          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 max-w-2xl mx-auto leading-relaxed">
            O Mony reúne controle diário automático, previsão de saldo de 90 dias, Preço-Teto B3 (Bazin, Graham &amp; Gordon),
            leitor de notas SINACOR com DARF automático, finanças do casal e DRE para PJ/MEI.
          </p>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <Link
              href="/auth/signup"
              className="liquid-btn liquid-btn-primary px-7 py-3.5 rounded-2xl text-sm font-bold inline-flex items-center gap-2 shadow-lg"
            >
              Começar Agora Grátis
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/auth/login"
              className="liquid-btn liquid-btn-glass px-6 py-3.5 rounded-2xl text-sm font-semibold"
            >
              Já tenho conta
            </Link>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 pt-4 text-xs text-slate-600 dark:text-slate-300">
            <span className="inline-flex items-center gap-1.5"><CheckCircle2 className="w-4 h-4 text-emerald-500" /> 100+ Bancos Open Finance</span>
            <span className="inline-flex items-center gap-1.5"><Mic className="w-4 h-4 text-violet-500" /> Lançamento por Voz &amp; WhatsApp</span>
            <span className="inline-flex items-center gap-1.5"><Plug className="w-4 h-4 text-blue-500" /> Servidor MCP (Claude / ChatGPT)</span>
            <span className="inline-flex items-center gap-1.5"><TrendingUp className="w-4 h-4 text-amber-500" /> Notas SINACOR &amp; DARF B3</span>
          </div>

          {/* EPIC-017/018 Wave 3: Interactive Visual Dashboard Hero Mockup */}
          <div className="mt-4 max-w-3xl mx-auto space-y-3 pt-2">
            <div className="inline-flex max-w-full overflow-x-auto p-1 rounded-xl bg-white/60 dark:bg-white/10 border border-white/70 dark:border-white/15 gap-1">
              {(
                [
                  ['bancos', '🏦 Bancos', '🏦 Bancos & Comprometido'],
                  ['cartoes', '💳 Cartões', '💳 Cartões & Ciclo'],
                  ['invest', '📈 B3', '📈 Carteira B3'],
                ] as const
              ).map(([id, shortLbl, fullLbl]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setHeroPreviewTab(id)}
                  className={`px-3.5 min-h-[38px] sm:min-h-[32px] py-1.5 rounded-lg text-xs sm:text-[11px] font-bold transition-colors duration-150 whitespace-nowrap shrink-0 ${
                    heroPreviewTab === id
                      ? 'liquid-nav-active shadow-sm'
                      : 'text-slate-600 dark:text-slate-300 hover:bg-white/50 dark:hover:bg-white/10'
                  }`}
                >
                  <span className="sm:hidden">{shortLbl}</span>
                  <span className="hidden sm:inline">{fullLbl}</span>
                </button>
              ))}
            </div>

            {heroPreviewTab === 'bancos' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left mony-month-fade">
                <div className="glass-card p-4 border-emerald-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                      Dinheiro nos Bancos
                    </span>
                    <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 whitespace-nowrap shrink-0">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
                      Open Finance Live
                    </span>
                  </div>
                  <p className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    R$ 32.480,50
                  </p>
                  <div className="flex items-center gap-1.5 flex-wrap pt-1">
                    <span className="text-[10px] px-2 py-0.5 rounded-md bg-white/80 dark:bg-white/10 font-semibold text-slate-700 dark:text-slate-200">
                      Nubank · R$ 14.200
                    </span>
                    <span className="text-[10px] px-2 py-0.5 rounded-md bg-white/80 dark:bg-white/10 font-semibold text-slate-700 dark:text-slate-200">
                      Itaú · R$ 11.880
                    </span>
                    <span className="text-[10px] px-2 py-0.5 rounded-md bg-white/80 dark:bg-white/10 font-semibold text-slate-700 dark:text-slate-200">
                      Inter · R$ 6.400
                    </span>
                  </div>
                </div>
                <div className="glass-card p-4 border-rose-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-rose-700 dark:text-rose-300">
                      Comprometido no Mês
                    </span>
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-700 dark:text-blue-300">
                      Sobra livre: 68%
                    </span>
                  </div>
                  <p className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    R$ 7.890,00
                  </p>
                  <div className="h-2 rounded-full bg-slate-200/80 dark:bg-white/10 overflow-hidden mt-2">
                    <div className="h-full w-[32%] rounded-full bg-gradient-to-r from-rose-500 to-amber-500" />
                  </div>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    Faturas em aberto + Contas fixas previstas
                  </p>
                </div>
              </div>
            )}

            {heroPreviewTab === 'cartoes' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left mony-month-fade">
                <div className="glass-card p-4 border-violet-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-violet-700 dark:text-violet-300">
                      Nubank Ultravioleta
                    </span>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                      ✨ Melhor dia!
                    </span>
                  </div>
                  <p className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    R$ 3.420,00
                  </p>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    22% do limite usado · Fecha dia 10 · Vence dia 17
                  </p>
                </div>
                <div className="glass-card p-4 border-blue-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-blue-700 dark:text-blue-300">
                    Itaú Personnalité Black
                  </span>
                  <p className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    R$ 1.890,00
                  </p>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    14% do limite usado · 8 parcelas futuras rastreadas
                  </p>
                </div>
              </div>
            )}

            {heroPreviewTab === 'invest' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left mony-month-fade">
                <div className="glass-card p-4 border-emerald-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                    Patrimônio B3 &amp; Renda Fixa
                  </span>
                  <p className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    R$ 184.900,00
                  </p>
                  <p className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                    +14,8% (12m) · Proventos: R$ 1.420/mês
                  </p>
                </div>
                <div className="glass-card p-4 border-indigo-500/30 bg-white/70 dark:bg-slate-900/50 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
                    Mony Valuer · Oportunidades
                  </span>
                  <p className="text-sm font-bold text-slate-900 dark:text-white pt-1">
                    BBAS3 · TAEE11 · MXRF11 abaixo do Preço Teto
                  </p>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    DARF e Bens e Direitos IRPF prontos em 1 clique
                  </p>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* 6 Superpowers Grid */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {FEATURES.map((f) => {
            const Icon = f.icon
            return (
              <div key={f.title} className="glass-card p-6 space-y-3">
                <span
                  className="w-11 h-11 rounded-2xl flex items-center justify-center text-white shadow-sm"
                  style={{ background: 'var(--accent)' }}
                >
                  <Icon className="w-5 h-5" />
                </span>
                <h2 className="text-base font-extrabold text-slate-900 dark:text-white">{f.title}</h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{f.desc}</p>
              </div>
            )
          })}
        </section>

        {/* Interactive Live Wealth & Dividend Snowball Simulator */}
        <section className="glass-panel p-6 sm:p-8 space-y-6" aria-label="Simulador interativo de independência financeira">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <span className="text-[11px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400 inline-flex items-center gap-1.5">
                <Calculator className="w-3.5 h-3.5" /> Experimente ao vivo
              </span>
              <h2 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-white mt-0.5">
                Simule sua Bola de Neve de Patrimônio &amp; Dividendos B3
              </h2>
            </div>
            <Link
              href="/auth/signup"
              className="liquid-btn liquid-btn-primary px-4 py-2.5 rounded-xl text-xs font-bold inline-flex items-center gap-1.5 self-start sm:self-auto"
            >
              Salvar Meu Plano no Mony
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
            <div className="lg:col-span-6 space-y-4">
              <div>
                <div className="flex justify-between text-xs font-semibold mb-1">
                  <label htmlFor="lp-save">Aporte mensal</label>
                  <strong className="text-blue-600 dark:text-blue-400">{brl(monthlySave)}/mês</strong>
                </div>
                <input
                  id="lp-save"
                  type="range"
                  min={200}
                  max={15000}
                  step={100}
                  value={monthlySave}
                  onChange={(e) => setMonthlySave(Number(e.target.value))}
                  className="w-full accent-blue-600"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold mb-1">
                  <label htmlFor="lp-years">Prazo de acumulação</label>
                  <strong className="text-blue-600 dark:text-blue-400">{years} anos</strong>
                </div>
                <input
                  id="lp-years"
                  type="range"
                  min={2}
                  max={30}
                  step={1}
                  value={years}
                  onChange={(e) => setYears(Number(e.target.value))}
                  className="w-full accent-blue-600"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold mb-1">
                  <label htmlFor="lp-yield">Rentabilidade anual estimada</label>
                  <strong className="text-blue-600 dark:text-blue-400">{annualYield}% a.a.</strong>
                </div>
                <input
                  id="lp-yield"
                  type="range"
                  min={6}
                  max={18}
                  step={0.5}
                  value={annualYield}
                  onChange={(e) => setAnnualYield(Number(e.target.value))}
                  className="w-full accent-blue-600"
                />
              </div>
            </div>

            <div className="lg:col-span-6 grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="glass-card p-5 border-emerald-400/40 bg-emerald-500/8 sm:col-span-2">
                <p className="text-xs font-semibold text-emerald-700 dark:text-emerald-300">Patrimônio Projetado em {years} anos</p>
                <p className="text-3xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1 tabular-nums">
                  {brl(sim.fv)}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                  Renda passiva estimada isenta: <strong>{brl(sim.passiveMonthly)}/mês</strong>
                </p>
              </div>
              <div className="glass-card p-4">
                <p className="text-[11px] text-slate-500">Total Investido do Bolso</p>
                <p className="text-lg font-extrabold text-slate-900 dark:text-white mt-0.5 tabular-nums">{brl(sim.invested)}</p>
              </div>
              <div className="glass-card p-4">
                <p className="text-[11px] text-slate-500">Juros Compostos Ganhos</p>
                <p className="text-lg font-extrabold text-blue-600 dark:text-blue-400 mt-0.5 tabular-nums">+{brl(sim.interest)}</p>
              </div>
            </div>
          </div>
        </section>

        {/* FAQ Section (SEO + Conversion) */}
        <section className="glass-panel p-6 sm:p-8 space-y-4" aria-label="Perguntas frequentes">
          <h2 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-white">
            Perguntas Frequentes
          </h2>
          <div className="space-y-2.5">
            {FAQS.map((item, idx) => {
              const isOpen = openFaq === idx
              return (
                <div key={item.q} className="glass-card overflow-hidden">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    className="w-full px-5 py-4 text-left flex items-center justify-between gap-3 text-sm font-bold text-slate-900 dark:text-white"
                  >
                    <span>{item.q}</span>
                    <ChevronDown
                      className={`w-4 h-4 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`}
                    />
                  </button>
                  {isOpen && (
                    <div className="px-5 pb-4 text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed border-t border-slate-200/50 dark:border-white/10 pt-3">
                      {item.a}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </section>

        {/* Footer */}
        <footer className="glass-panel px-6 py-4 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
          <span>© {new Date().getFullYear()} Mony · Gestão Financeira Inteligente</span>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Link href="/terms" className="hover:underline whitespace-nowrap">Termos de Uso</Link>
            <Link href="/privacy" className="hover:underline whitespace-nowrap">Política de Privacidade (LGPD)</Link>
            <Link href="/auth/login" className="hover:underline font-semibold text-blue-600 dark:text-blue-400 whitespace-nowrap">Acessar Painel →</Link>
          </div>
        </footer>
      </div>
    </main>
  )
}
