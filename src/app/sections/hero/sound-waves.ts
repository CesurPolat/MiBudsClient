import { afterNextRender, ChangeDetectionStrategy, Component, DestroyRef, ElementRef, inject, viewChild } from '@angular/core';

@Component({
  selector: 'app-sound-waves', changeDetection: ChangeDetectionStrategy.OnPush,
  template: '<canvas #surface aria-hidden="true"></canvas>',
  styles: [':host,canvas{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}:host{z-index:-1;overflow:hidden}']
})
export class SoundWaves {
  private readonly canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('surface');
  constructor() {
    const lifetime = inject(DestroyRef);
    afterNextRender(() => {
      const canvas = this.canvas().nativeElement;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const reduced = matchMedia('(prefers-reduced-motion: reduce)');
      let frame = 0, visible = true, phase = 0, last = 0, started = false;
      let gradient: CanvasGradient | null = null;
      let strands = 36, steps = 120;

      const rebuildSurface = () => {
        const dpr = Math.min(devicePixelRatio, 1.5);
        canvas.width = Math.max(1, Math.round(canvas.clientWidth * dpr));
        canvas.height = Math.max(1, Math.round(canvas.clientHeight * dpr));
        const compact = canvas.clientWidth < 700;
        strands = compact ? 22 : 36;
        steps = compact ? 72 : 120;
        gradient = ctx.createLinearGradient(0, 0, canvas.width, 0);
        gradient.addColorStop(0, '#5499ff');
        gradient.addColorStop(.37, '#295298');
        gradient.addColorStop(.68, '#72ceff');
        gradient.addColorStop(1, '#808dff');
      };

      const draw = () => {
        const w = canvas.width, h = canvas.height;
        if (!w || !h || !gradient) return;
        ctx.clearRect(0, 0, w, h);
        ctx.strokeStyle = gradient;
        const denom = strands - 1;
        for (let strand = 0; strand < strands; strand++) {
          const s = strand / denom;
          ctx.beginPath();
          ctx.globalAlpha = .13 + .45 * Math.pow(Math.sin(s * Math.PI), 8);
          ctx.lineWidth = (strand % 6 === 0 ? 1.3 : .65) * w / 1300;
          for (let x = 0; x <= steps; x++) {
            const t = x / steps;
            const swell = Math.sin(t * 8.6 + phase * .52 + .62 * s);
            const y = .63 + .085 * swell + .063 * Math.sin(t * 15.6 - phase * .7 + s)
                      + (s - .5) * (.045 + .13 * Math.pow(Math.cos(t * 8 - phase * .3), 2));
            if (x === 0) ctx.moveTo(0, y * h); else ctx.lineTo(t * w, y * h);
          }
          ctx.stroke();
        }
      };

      function stop() { cancelAnimationFrame(frame); frame = 0; last = 0; }
      const tick = (now: number) => {
        if (!visible || document.hidden || reduced.matches) { stop(); return; }
        if (now - last >= 55) {
          phase += Math.min((now - last) / 1000, .05);
          draw();
          last = now;
        }
        frame = requestAnimationFrame(tick);
      };
      const sync = () => {
        stop();
        if (!started) return;
        if (visible && !document.hidden && !reduced.matches) frame = requestAnimationFrame(tick);
        else if (reduced.matches) draw();
      };
      const start = () => {
        if (started) return;
        started = true;
        rebuildSurface();
        draw();
        sync();
      };

      const size = new ResizeObserver(() => {
        if (!started) return;
        rebuildSurface();
        draw();
      });
      const visibility = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; sync(); });
      size.observe(canvas);
      visibility.observe(canvas);
      document.addEventListener('visibilitychange', sync);
      reduced.addEventListener('change', sync);

      const idleTimer = window.setTimeout(start, 600);
      lifetime.onDestroy(() => {
        clearTimeout(idleTimer);
        stop(); size.disconnect(); visibility.disconnect();
        document.removeEventListener('visibilitychange', sync);
        reduced.removeEventListener('change', sync);
      });
    });
  }
}
