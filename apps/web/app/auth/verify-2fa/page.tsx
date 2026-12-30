import Link from 'next/link'
import { TwoFASetup } from '@/components/auth/TwoFASetup'
import { MonyLogo } from '@/components/brand/MonyLogo'
import { ThemeToggleButton } from '@/components/ui/ThemeToggleButton'

export const metadata = {
  title: 'Ativar 2FA',
  description: 'Ative a autenticação em dois fatores na sua conta Mony',
}

export default function Verify2FAPage() {
  return (
    <main id="main-content" className="min-h-screen flex items-center justify-center px-4 py-12">
      <div className="glass-panel p-8 w-full max-w-md">
        <div className="mb-8 flex items-center justify-between gap-3">
          <Link href="/" className="inline-flex">
            <MonyLogo size="lg" showWordmark />
          </Link>
          <ThemeToggleButton />
        </div>

        <TwoFASetup />
      </div>
    </main>
  )
}
