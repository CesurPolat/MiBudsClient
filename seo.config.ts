import { createSoftwareApplicationJsonLd, defineSeoConfig } from 'ngx-seo-kit/config';

import { siteLocales, defaultLocale, homePaths } from './src/app/site-locales';
export default defineSeoConfig({
  siteUrl: 'https://mibuds.cesurpolat.dev',
  metadata: {
    title: 'MiBudsClient – Xiaomi and Redmi earbud control for Windows and Linux',
    description:
      'Monitor battery levels and manage noise control, EQ presets, touch gestures, spatial audio, and low-latency mode for Xiaomi and Redmi earbuds on Windows and Linux.',
    canonical: 'https://mibuds.cesurpolat.dev/',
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
        url: 'https://mibuds.cesurpolat.dev/',
        image: 'https://mibuds.cesurpolat.dev/media/acik.webp',
        description:
          'An open-source Python and Flet desktop client for Xiaomi and Redmi earbuds on Windows and Linux.',
        operatingSystem: 'Windows, Linux',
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
    routes: Object.values(homePaths).map(path => ({ path, changefreq: 'weekly', priority: 1.0 })),
  },
  robots: {
    output: 'public/robots.txt',
    groups: [{ userAgent: '*', allow: ['/'] }],
  },
});
