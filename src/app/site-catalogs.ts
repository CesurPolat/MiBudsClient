import type { LocaleCode } from './site-locales';

const loaders: Record<LocaleCode, () => Promise<{ default: Record<string, string> }>> = {
  'en-US': () => import('../../i18n/en-US.json'),
  'tr-TR': () => import('../../i18n/tr-TR.json'),
  'de-DE': () => import('../../i18n/de-DE.json'),
  'fr-FR': () => import('../../i18n/fr-FR.json'),
  'es-ES': () => import('../../i18n/es-ES.json'),
  'ru-RU': () => import('../../i18n/ru-RU.json'),
  'ar-SA': () => import('../../i18n/ar-SA.json'),
  'zh-CN': () => import('../../i18n/zh-CN.json'),
};

export async function loadSiteCatalog(code: LocaleCode) {
  return (await loaders[code]()).default;
}
