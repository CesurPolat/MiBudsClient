import { createSoftwareApplicationJsonLd, defineSeoConfig } from 'ngx-seo-kit/config';

import { siteLocales, defaultLocale, homePaths } from './src/app/site-locales';
export default defineSeoConfig({
  siteUrl: 'https://mibuds.cesurpolat.dev',
  metadata: {
    title: 'Xiaomi Earbuds & Redmi Buds PC App (Win 11/10) – MiBudsClient',
    description:
      'Free, open-source Xiaomi Earbuds & Redmi Buds app for PC (Windows 11/10 & Linux). Control ANC, battery, EQ, touch gestures & Game Mode natively.',
    canonical: 'https://mibuds.cesurpolat.dev/',
    robots: 'index, follow, max-image-preview:large',
    image: 'https://mibuds.cesurpolat.dev/media/acik.webp',
    ogType: 'website',
    siteName: 'MiBudsClient',
    locale: 'en_US',
    i18n: {
      provider: 'ngx-translate',
      defaultLocale: defaultLocale.code,
      locales: siteLocales.map(({ code }) => code),
      pages: { home: homePaths },
    },
    twitterCard: 'summary_large_image',
    jsonLd: [
      createSoftwareApplicationJsonLd({
        name: 'MiBudsClient',
        alternateName: ['Xiaomi Earbuds PC App', 'Redmi Buds PC App'],
        url: 'https://mibuds.cesurpolat.dev/',
        sameAs: ['https://github.com/CesurPolat/MiBudsClient'],
        image: 'https://mibuds.cesurpolat.dev/media/acik.webp',
        description:
          'Free, open-source Xiaomi Earbuds and Redmi Buds PC app for Windows 11, Windows 10, and Linux—native Bluetooth control for ANC, battery, EQ, touch gestures, and Game Mode.',
        operatingSystem: 'Windows 11, Windows 10, Linux',
        applicationCategory: 'UtilitiesApplication',
        softwareVersion: '0.4.0',
        downloadUrl: 'https://github.com/CesurPolat/MiBudsClient/releases',
        license: 'https://www.gnu.org/licenses/gpl-3.0.html',
        featureList: [
          'ANC, transparency, and adaptive noise control',
          'Battery monitoring with charging indicators and history chart',
          'Idle disconnect after configurable inactivity',
          'Low-latency Game Mode with fullscreen auto-detection and Include/Exclude lists',
          'Earbud and software EQ presets with custom profiles',
          'Spatial audio, head tracking, and virtual surround',
          'Touch control customization (tap, long press, swipe)',
          'System tray controls and desktop notifications',
          '27 locale options across 24 languages with Arabic RTL support',
        ],
        author: {
          '@type': 'Person',
          name: 'Cesur Polat',
          url: 'https://cesurpolat.dev',
        },
        offers: {
          price: 0,
          priceCurrency: 'USD',
        },
      }),
    ],
  },
  sitemap: {
    output: 'public/sitemap.xml',
    stylesheet: true,
    routes: Object.values(homePaths).map(path => ({ path, changefreq: 'weekly', priority: 1.0 })),
  },
  robots: {
    output: 'public/robots.txt',
    groups: [{ userAgent: '*', allow: ['/'] }],
  },
});
