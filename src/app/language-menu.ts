import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { NgxSeoLocaleService } from 'ngx-seo-kit/angular';

@Component({
  selector: 'app-language-menu',
  template: `
    <details>
      <summary [attr.aria-label]="locale.active.menuLabel">{{ locale.active.label }}</summary>
      <ul>
        @for (option of locale.links; track option.code) {
          <li><a [href]="option.href" [attr.lang]="option.code" [attr.hreflang]="option.code"
            [attr.aria-current]="option.active ? 'page' : null">{{ option.label }}</a></li>
        }
      </ul>
    </details>
  `,
  styleUrl: './language-menu.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LanguageMenu {
  protected readonly locale = inject(NgxSeoLocaleService);
}
