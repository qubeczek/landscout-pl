import { defineConfig } from 'astro/config';
import node from '@astrojs/node';
import { loadEnv } from 'vite';

// .env nie trafia do process.env w chwili wczytywania configu — czytamy go jawnie.
const ENV = { ...loadEnv(process.env.NODE_ENV ?? 'development', process.cwd(), ''), ...process.env };
const HOSTS = (ENV.ALLOWED_HOSTS ?? '')
  .split(',')
  .map((h) => h.trim())
  .filter(Boolean);

// Strona przeglądania działek + lekki backend (API routes) do mutacji i wyzwalania
// skili Claude Code. Dane czytane wprost z ../properties/listings (jedno źródło prawdy).
// Strony (index, /dzialka/[id]) są prerenderowane (w dev renderowane na żądanie z aktualnych .md);
// endpointy /api/* działają server-side (output: 'server'). Serwowanie dla telefonu: `npm run start`.
export default defineConfig({
  output: 'server',
  adapter: node({ mode: 'standalone' }),
  server: { host: true, port: 4321 },
  // Strona działa publicznie z `astro dev`: pasek narzędzi Astro zasłaniał dół ekranu na telefonie.
  devToolbar: { enabled: false },
  // Zbudowany serwer stoi za proxy (Caddy). Bez listy zaufanych domen Astro ignoruje Host/X-Forwarded-*
  // i przyjmuje origin http://localhost — wtedy kontrola CSRF odrzuca POST formularza logowania (403).
  // Te same hosty co dla dev-serwera; wpis z kropką na początku (.example.com) = dowolna subdomena.
  security: {
    allowedDomains: HOSTS.map((h) => ({ hostname: h.startsWith('.') ? `**${h}` : h })),
  },
  // Dev-serwer Vite blokuje nieznane nazwy hostów ("Blocked request"). Dodatkowe hosty (np. domena
  // tailnetu Tailscale dla dostępu z telefonu) podaj w env ALLOWED_HOSTS, po przecinku,
  // np. ALLOWED_HOSTS=.tail1234.ts.net,moj-host.example.com
  vite: {
    server: {
      allowedHosts: HOSTS,
    },
  },
});
