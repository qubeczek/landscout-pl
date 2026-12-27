import type { APIRoute } from 'astro';
import { checkPassword, signSession, SESSION_COOKIE } from '../../../server/auth';
import { blokada, nieudane, udane, ipKlienta } from '../../../server/limit';

export const prerender = false;

// Logowanie wspólnym hasłem. Po sukcesie: podpisana sesja w cookie na 30 dni.
// Limit prób: 5 błędów z IP albo 60 łącznie w 15 min → blokada (src/server/limit.ts).
export const POST: APIRoute = async ({ request, cookies, redirect, clientAddress }) => {
  const form = await request.formData();
  const pw = form.get('password');
  // Sprawdzenie i zapis próby bez await pomiędzy — równoległe żądania nie prześlizgną się pod limitem.
  const ip = ipKlienta(request, clientAddress);
  const min = blokada(ip);
  if (min) return redirect(`/login?b=${min}`, 302);
  if (!checkPassword(typeof pw === 'string' ? pw : '')) {
    nieudane(ip);
    console.warn(`[login] nieudane logowanie: ip=${ip}`);
    await new Promise((r) => setTimeout(r, 600)); // lekkie spowolnienie prób zgadywania
    return redirect('/login?e=1', 302);
  }
  udane(ip);
  // Za proxy HTTPS cookie tylko po https; bezpośrednio po http (lokalnie) bez Secure.
  const https = request.headers.get('x-forwarded-proto') === 'https' || new URL(request.url).protocol === 'https:';
  cookies.set(SESSION_COOKIE, signSession('ok'), {
    path: '/', httpOnly: true, sameSite: 'lax', maxAge: 60 * 60 * 24 * 30, secure: https,
  });
  return redirect('/', 302);
};
