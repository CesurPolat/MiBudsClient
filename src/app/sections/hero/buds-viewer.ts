import { NgOptimizedImage } from '@angular/common';
import { afterNextRender, ChangeDetectionStrategy, Component, DestroyRef, ElementRef, inject, signal, viewChild } from '@angular/core';
import type { Pose } from './buds-renderer';

const PRESETS: Pose[] = [
  { open: 0, lift: 0 },
  { open: 103, lift: 0 },
  { open: 108, lift: 1 }
];

@Component({
  selector: 'app-buds-viewer', imports: [NgOptimizedImage],
  templateUrl: './buds-viewer.html', styleUrl: './buds-viewer.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class BudsViewer {
  private readonly canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('surface');
  private readonly lifetime = inject(DestroyRef);
  private readonly pose: Pose = { ...PRESETS[0] };
  private renderer?: { draw(p: Pose): void; destroy(): void };
  private loadStarted = false;
  private abort?: AbortController;
  protected readonly ready = signal(false);
  protected readonly active = signal(0);
  protected readonly views = [
    { poster: 'media/kapali.webp', alt: 'Closed charging case on a dark stone plinth' },
    { poster: 'media/acik.webp', alt: 'Open charging case with both earbuds seated' },
    { poster: 'media/lifted.webp', alt: 'The left and right earbuds lifted out of the case' }
  ];

  constructor() {
    afterNextRender(() => {
      const abort = new AbortController();
      this.abort = abort;
      this.lifetime.onDestroy(() => {
        abort.abort();
        this.renderer?.destroy();
      });

      if (window.scrollY > 0) {
        void this.ensureRenderer();
        return;
      }

      const trigger = () => {
        void this.ensureRenderer();
      };
      const opts: AddEventListenerOptions = { once: true, passive: true, signal: abort.signal };
      window.addEventListener('scroll', trigger, opts);
      window.addEventListener('wheel', trigger, opts);
      window.addEventListener('touchstart', trigger, opts);
      window.addEventListener('pointerdown', trigger, opts);
      window.addEventListener('keydown', trigger, { once: true, signal: abort.signal });
    });
  }

  private async ensureRenderer() {
    if (this.loadStarted || !this.abort || this.abort.signal.aborted) return;
    this.loadStarted = true;
    const abort = this.abort;
    const canvas = this.canvas().nativeElement;
    const resize = new ResizeObserver(() => this.paint());
    this.lifetime.onDestroy(() => resize.disconnect());
    canvas.addEventListener('webglcontextlost', () => { this.ready.set(false); }, { signal: abort.signal });
    try {
      const { createRenderer } = await import('./buds-renderer');
      if (abort.signal.aborted) return;
      this.renderer = await createRenderer(canvas, abort.signal);
      if (abort.signal.aborted) { this.renderer.destroy(); return; }
      resize.observe(canvas);
      this.paint();
      this.ready.set(true);
    } catch { /* The three photographed model poses remain available. */ }
  }

  seek(progress: number) {
    const p = Math.max(0, Math.min(1, progress));
    if (p <= 0.48) {
      const t = Math.sin((p / 0.48) * (Math.PI / 2));
      this.pose.open = PRESETS[0].open + (PRESETS[1].open - PRESETS[0].open) * t;
      this.pose.lift = 0;
    } else {
      const t = -(Math.cos(Math.PI * ((p - 0.48) / 0.52)) - 1) / 2;
      this.pose.open = PRESETS[1].open + (PRESETS[2].open - PRESETS[1].open) * t;
      this.pose.lift = PRESETS[1].lift + (PRESETS[2].lift - PRESETS[1].lift) * t;
    }
    this.active.set(p < .24 ? 0 : p < .74 ? 1 : 2);
    if (p > 0.01) void this.ensureRenderer();
    this.paint();
  }

  private paint() {
    this.renderer?.draw(this.pose);
  }
}
