import { ImageResponse } from 'next/og'

export const runtime = 'edge'
export const alt = 'Mony — Gestão Financeira Inteligente, Open Finance, Valuer B3 & IRPF Automático'
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: '100%',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          padding: '64px 72px',
          background: 'linear-gradient(135deg, #050914 0%, #0f172a 50%, #1e3a8a 100%)',
          color: '#ffffff',
          fontFamily: 'sans-serif',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
          <div
            style={{
              width: 58,
              height: 58,
              borderRadius: 18,
              background: 'linear-gradient(135deg, #0071E3, #6366f1)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 30,
              fontWeight: 900,
            }}
          >
            M
          </div>
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span style={{ fontSize: 32, fontWeight: 800, letterSpacing: '-0.02em' }}>Mony</span>
            <span style={{ fontSize: 15, color: '#93c5fd', fontWeight: 600 }}>
              Open Finance · Valuer B3 · IRPF & DARF · Mony IA + MCP
            </span>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 18, maxWidth: 980 }}>
          <div
            style={{
              fontSize: 56,
              fontWeight: 800,
              lineHeight: 1.12,
              letterSpacing: '-0.03em',
            }}
          >
            Todas as suas finanças, carteira B3 e IRPF com clareza absoluta.
          </div>
          <div style={{ fontSize: 24, color: '#cbd5e1', lineHeight: 1.4 }}>
            Fluxo de caixa 90 dias, Preço-Teto Bazin/Graham/Gordon, Nota SINACOR, Modo Casal, DRE PJ/MEI e Lançamento por Voz.
          </div>
        </div>

        <div style={{ display: 'flex', gap: 16 }}>
          {['100+ Bancos Open Finance', 'Valuer B3 + DARF 6015', 'Voz, WhatsApp & MCP', 'Apple Liquid Glass'].map(
            (badge) => (
              <div
                key={badge}
                style={{
                  padding: '10px 20px',
                  borderRadius: 999,
                  background: 'rgba(255,255,255,0.1)',
                  border: '1px solid rgba(255,255,255,0.2)',
                  fontSize: 16,
                  fontWeight: 600,
                  color: '#e2e8f0',
                }}
              >
                {badge}
              </div>
            )
          )}
        </div>
      </div>
    ),
    { ...size }
  )
}
