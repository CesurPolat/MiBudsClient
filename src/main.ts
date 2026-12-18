import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { SiteRoot } from './app/site-root';

bootstrapApplication(SiteRoot, appConfig)
  .catch((err) => console.error(err));
