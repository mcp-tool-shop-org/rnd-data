// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import tailwindcss from '@tailwindcss/vite';

// https://astro.build/config
export default defineConfig({
  site: 'https://mcp-tool-shop-org.github.io',
  base: '/rnd-data',
  integrations: [
    starlight({
      title: 'rnd-data',
      description: "The raw data behind the studio's research: every run's receipts and outputs, pinned by SHA-256.",
      logo: {
        src: './src/assets/logo.png',
        alt: 'rnd-data',
        href: '/rnd-data/',
        replacesTitle: false,
      },
      disable404Route: true,
      social: [
        { icon: 'github', label: 'GitHub', href: 'https://github.com/mcp-tool-shop-org/rnd-data' },
      ],
      sidebar: [
        {
          label: 'Handbook',
          items: [{ autogenerate: { directory: 'handbook' } }],
        },
      ],
      customCss: ['./src/styles/starlight-custom.css'],
      components: {
        Search: '@mcptoolshop/site-theme/components/starlight/Search.astro',
      },
    }),
  ],
  vite: {
    plugins: [tailwindcss()],
  },
});
