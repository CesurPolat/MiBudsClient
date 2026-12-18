import { ApplicationConfig, inject, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideClientHydration, withEventReplay } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { TranslateService, provideTranslateService } from '@ngx-translate/core';
import { provideNgxSeo, provideNgxSeoLocale } from 'ngx-seo-kit/angular';
import { firstValueFrom } from 'rxjs';
import seoConfig from '../../seo.config';
import { App } from './app';
import { loadSiteCatalog } from './site-catalogs';
import { siteLocales, type LocaleCode } from './site-locales';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideClientHydration(withEventReplay()),
    provideRouter(siteLocales.map(locale => ({
      path: locale.segment,
      pathMatch: 'full',
      component: App,
    }))),
    provideTranslateService(),
    provideNgxSeo(seoConfig),
    provideNgxSeoLocale({
      locales: siteLocales,
      loadCatalog: code => loadSiteCatalog(code as LocaleCode),
      applyTranslations: async ({ locale, defaultLocale, catalog, fallbackCatalog }) => {
        const translate = inject(TranslateService);
        translate.setTranslation(defaultLocale, fallbackCatalog as Record<string, string>);
        if (locale !== defaultLocale) translate.setTranslation(locale, catalog as Record<string, string>);
        await firstValueFrom(translate.setFallbackLang(defaultLocale));
        await firstValueFrom(translate.use(locale));
      },
    }),
  ],
};
