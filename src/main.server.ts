import { BootstrapContext, bootstrapApplication } from '@angular/platform-browser';
import { SiteRoot } from './app/site-root';
import { config } from './app/app.config.server';

const bootstrap = (context: BootstrapContext) =>
    bootstrapApplication(SiteRoot, config, context);

export default bootstrap;
