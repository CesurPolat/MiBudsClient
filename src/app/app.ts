import { NgOptimizedImage } from '@angular/common';
import { afterNextRender, ChangeDetectionStrategy, Component, DestroyRef, ElementRef, inject } from '@angular/core';
import { Features } from './sections/features/features';
import { DeviceGallery } from './sections/device-gallery/device-gallery';
import { Hero } from './sections/hero/hero';

@Component({
  selector: 'app-root', imports: [Hero, Features, DeviceGallery, NgOptimizedImage],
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

  protected readonly questions = [
    { q: 'Will my earbuds work with MiBudsClient?', a: 'The device catalog determines which controls are available for each Xiaomi or Redmi model, and behavior can vary by firmware and regional variant. Redmi Buds 6 Play is the hardware reference for battery readings, low latency, EQ presets, and gesture read/write checks.' },
    { q: 'How do I connect for the first time?', a: 'Pair and connect your earbuds in your computer’s Bluetooth settings, then launch MiBudsClient. It looks for connected, recognized devices and shows the controls available for your model.' },
    { q: 'Can I change my touch controls?', a: 'Yes. Read and edit left and right assignments for single tap, double tap, triple tap, long press, and swipe. Available actions and gestures depend on your earbuds.' },
    { q: 'What desktop and audio features are included?', a: 'Beyond noise control, battery history, EQ, and low-latency mode, MiBudsClient includes system tray controls, desktop notifications with battery info, idle disconnect, spatial audio and head tracking where supported, run at startup, and a built-in update checker.' },
    { q: 'Which languages does MiBudsClient support?', a: 'MiBudsClient offers 27 locale options across 24 languages with instant switching, including Arabic right-to-left (RTL) layout support.' },
    { q: 'Is MiBudsClient free?', a: 'Yes. MiBudsClient is an independent, open-source community project built with Python and Flet under the GPL-3.0 license, and is not affiliated with Xiaomi.' }
  ];
}