export const siteLocales = [
  { code: 'en-US', segment: '', label: 'English', menuLabel: 'Language' },
  { code: 'tr-TR', segment: 'tr', label: 'Türkçe', menuLabel: 'Dil' },
  { code: 'de-DE', segment: 'de', label: 'Deutsch', menuLabel: 'Sprache' },
  { code: 'fr-FR', segment: 'fr', label: 'Français', menuLabel: 'Langue' },
  { code: 'es-ES', segment: 'es', label: 'Español', menuLabel: 'Idioma' },
  { code: 'ru-RU', segment: 'ru', label: 'Русский', menuLabel: 'Язык' },
  { code: 'ar-SA', segment: 'ar', label: 'العربية', menuLabel: 'اللغة' },
  { code: 'zh-CN', segment: 'zh', label: '简体中文', menuLabel: '语言' },
] as const;

export type SiteLocale = typeof siteLocales[number];
export type LocaleCode = SiteLocale['code'];

export const defaultLocale = siteLocales[0];
export const homePaths = Object.fromEntries(siteLocales.map(({ code, segment }) => [code, segment ? `/${segment}/` : '/']));
