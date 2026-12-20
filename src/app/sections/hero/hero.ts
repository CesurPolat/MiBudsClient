import { TranslatePipe } from '@ngx-translate/core';
import { afterNextRender, ChangeDetectionStrategy, Component, DestroyRef, inject, input, signal, viewChild } from '@angular/core';
import { BudsViewer } from './buds-viewer';
import { SoundWaves } from './sound-waves';

@Component({
  selector: 'app-hero', imports: [TranslatePipe, BudsViewer, SoundWaves],
  templateUrl: './hero.html', styleUrl: './hero.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class Hero {
  readonly opening = input.required<HTMLElement>();
  readonly frame = input.required<HTMLElement>();
  private readonly viewer = viewChild.required(BudsViewer);
  private readonly lifetime = inject(DestroyRef);
  protected readonly motionEnabled = signal(false);

  constructor() {
    afterNextRender(() => {
      const track = this.opening();
      const frame = this.frame();
      const media = matchMedia('(prefers-reduced-motion: no-preference)');
      let raf = 0;

      const alignFrame = () => {
        track.style.setProperty('--sticky-top', Math.min(0, window.innerHeight - frame.offsetHeight) + 'px');
      };

      const updateProgress = () => {
        raf = 0;
        const max = track.offsetHeight - window.innerHeight;
        const progress = max > 0 ? Math.max(0, Math.min(1, -track.getBoundingClientRect().top / max)) : 0;
        this.viewer().seek(progress);
      };

      const onScroll = () => {
        if (!raf) raf = requestAnimationFrame(updateProgress);
      };

      const onResize = () => {
        alignFrame();
        onScroll();
      };

      const enable = () => {
        this.motionEnabled.set(true);
        track.classList.add('unboxing');
        alignFrame();
        window.addEventListener('scroll', onScroll, { passive: true });
        window.addEventListener('resize', onResize, { passive: true });
        if (window.scrollY > 0) updateProgress();
      };

      const disable = () => {
        window.removeEventListener('scroll', onScroll);
        window.removeEventListener('resize', onResize);
        if (raf) { cancelAnimationFrame(raf); raf = 0; }
        track.classList.remove('unboxing');
        track.style.removeProperty('--sticky-top');
        this.motionEnabled.set(false);
        this.viewer().seek(.48);
      };

      const sync = () => {
        if (media.matches) enable();
        else disable();
      };

      sync();
      media.addEventListener('change', sync);
      this.lifetime.onDestroy(() => {
        media.removeEventListener('change', sync);
        window.removeEventListener('scroll', onScroll);
        window.removeEventListener('resize', onResize);
        if (raf) cancelAnimationFrame(raf);
      });
    });
  }
}
