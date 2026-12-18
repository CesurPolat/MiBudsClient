import { RenderMode, ServerRoute } from '@angular/ssr';
import { siteLocales } from './site-locales';

export const serverRoutes: ServerRoute[] = siteLocales.map(locale => ({
  path: locale.segment,
  renderMode: RenderMode.Prerender,
}));
