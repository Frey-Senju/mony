import type { Metadata, Viewport } from 'next'
import { Inter } from 'next/font/google'
import { APPEARANCE_BOOTSTRAP_SCRIPT } from '@/app/_theme/model'
import { AppearanceProvider } from '@/app/_theme/provider'
import { LiquidGlassBackdrop } from '@/app/_theme/liquid-backdrop'
import { ToastProvider } from '@/components/ui/ToastProvider'
import './globals.css'

const inter = Inter({ subsets: ['latin'], display: 'swap' })

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#0071E3' },
    { media: '(prefers-color-scheme: dark)', color: '#050914' },
  ],
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
}

export const metadata: Metadata = {
  metadataBase: new URL('https://mony-kappa.vercel.app'),
  title: {
    template: '%s | Mony',
    default: 'Mony — Gestão Financeira Inteligente, Carteira B3, Valuer & IRPF',
  },
  description:
    'Plataforma financeira completa com Open Finance, Mony IA por Voz e MCP, Valuer B3 (Bazin, Graham e Gordon), leitor de notas SINACOR, IRPF & DARF automático, Modo Casal e DRE PJ/MEI.',
  keywords: [
    'controle financeiro pessoal',
    'open finance brasil',
    'carteira b3 dividendos',
    'preço teto bazin graham',
    'calculadora darf ações b3',
    'nota de corretagem sinacor',
    'finanças para casal',
    'dre mei pj',
  ],
  alternates: {
    canonical: '/',
  },
  openGraph: {
    type: 'website',
    locale: 'pt_BR',
    url: 'https://mony-kappa.vercel.app',
    siteName: 'Mony',
    title: 'Mony — Todas as suas finanças, investimentos B3 e IRPF com clareza absoluta',
    description:
      'Open Finance 100+ bancos, Valuer B3 (Bazin/Graham), leitor SINACOR + DARF 6015, Modo Casal, DRE PJ/MEI e Mony IA com Voz e MCP.',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'Mony — Finanças Pessoais, B3 Valuer & IRPF Automático',
    description:
      'Controle diário, previsão de 90 dias, Preço-Teto B3, leitor de notas SINACOR e Mony IA em visual Apple Liquid Glass.',
  },
  manifest: '/manifest.webmanifest',
  appleWebApp: {
    capable: true,
    statusBarStyle: 'default',
    title: 'Mony',
  },
  icons: {
    icon: [
      { url: '/icon.svg', type: 'image/svg+xml' },
      { url: '/icon-192.png', sizes: '192x192', type: 'image/png' },
    ],
    apple: [{ url: '/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="pt-BR" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: APPEARANCE_BOOTSTRAP_SCRIPT }} />
      </head>
      <body className={`${inter.className} min-h-screen antialiased`}>
        <a href="#main-content" className="skip-link">
          Pular para o conteúdo principal
        </a>
        <AppearanceProvider>
          <ToastProvider>
            <LiquidGlassBackdrop />
            <div className="relative z-10 min-h-screen flex flex-col">
              {children}
            </div>
          </ToastProvider>
        </AppearanceProvider>
      </body>
    </html>
  )
}
