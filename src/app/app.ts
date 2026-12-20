import { LanguageMenu } from './language-menu';
import { TranslatePipe } from '@ngx-translate/core';
import { NgOptimizedImage } from '@angular/common';
import { afterNextRender, ChangeDetectionStrategy, Component, DestroyRef, ElementRef, inject } from '@angular/core';
import { Features } from './sections/features/features';
import { DeviceGallery } from './sections/device-gallery/device-gallery';
import { Hero } from './sections/hero/hero';

@Component({
  selector: 'app-landing', imports: [LanguageMenu, TranslatePipe, Hero, Features, DeviceGallery, NgOptimizedImage],
  templateUrl: './app.html', styleUrls: ['./app.css', './opening-support.css'], changeDetection: ChangeDetectionStrategy.OnPush
})
export class App {
  protected readonly repo = 'https://github.com/CesurPolat/MiBudsClient';
  constructor() {
    const host: HTMLElement = inject(ElementRef).nativeElement;
    const lifetime = inject(DestroyRef);
    afterNextRender(() => {
      // The Angular base URL identifies the asset directory. Keep fragment links
      // on this document as well when the preview or shared URL has a query.
      if (location.search || location.pathname !== new URL(document.baseURI).pathname) {
        for (const anchor of host.querySelectorAll<HTMLAnchorElement>('a[href^="#"]')) {
          anchor.href = location.pathname + location.search + anchor.hash;
        }
      }
      const observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add('in-view');
          observer.unobserve(entry.target);
        }
      }, { threshold: .12 });
      host.querySelectorAll('[data-reveal]').forEach(node => observer.observe(node));
      lifetime.onDestroy(() => observer.disconnect());
    });
  }

  protected readonly comparisonRows = [
    { feature: 'compare.row.1.feature', mibuds: 'compare.row.1.mibuds', emulators: 'compare.row.1.emulators', windows: 'compare.row.1.windows' },
    { feature: 'compare.row.2.feature', mibuds: 'compare.row.2.mibuds', emulators: 'compare.row.2.emulators', windows: 'compare.row.2.windows' },
    { feature: 'compare.row.3.feature', mibuds: 'compare.row.3.mibuds', emulators: 'compare.row.3.emulators', windows: 'compare.row.3.windows' },
    { feature: 'compare.row.4.feature', mibuds: 'compare.row.4.mibuds', emulators: 'compare.row.4.emulators', windows: 'compare.row.4.windows' },
    { feature: 'compare.row.5.feature', mibuds: 'compare.row.5.mibuds', emulators: 'compare.row.5.emulators', windows: 'compare.row.5.windows' },
  ];

  protected readonly questions = [
    { q: 'faq.1.q', a: 'faq.1.a' },
    { q: 'faq.2.q', a: 'faq.2.a' },
    { q: 'faq.3.q', a: 'faq.3.a' },
    { q: 'faq.4.q', a: 'faq.4.a' },
    { q: 'faq.5.q', a: 'faq.5.a' },
    { q: 'faq.6.q', a: 'faq.6.a' },
    { q: 'faq.7.q', a: 'faq.7.a' },
    { q: 'faq.8.q', a: 'faq.8.a' },
  ];
}