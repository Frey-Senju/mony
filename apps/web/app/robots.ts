import type { MetadataRoute } from 'next'

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: '*',
        allow: ['/', '/auth/login', '/auth/signup', '/terms', '/privacy'],
        disallow: ['/dashboard/', '/settings/'],
      },
    ],
    sitemap: 'https://mony-kappa.vercel.app/sitemap.xml',
  }
}
