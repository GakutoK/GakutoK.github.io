import { defineConfig } from 'astro/config';
import publicAssets from './scripts/public-assets.mjs';

export default defineConfig({
  site: process.env.SITE_URL || undefined,
  integrations: [publicAssets()],
});
