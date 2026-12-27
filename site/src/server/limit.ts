// Limit nieudanych logowań (w pamięci procesu; restart serwera czyści liczniki). Server-only.
// Blokada po MAX_IP błędach z jednego IP albo MAX_RAZEM błędach ze wszystkich adresów w oknie OKNO_MS
// (hasło jest wspólne, więc limit łączny zatrzymuje zgadywanie z wielu adresów naraz).
// Udane logowanie czyści licznik IP. Blokada trwa, aż najstarszy błąd wypadnie z okna.
const OKNO_MS = 15 * 60e3;
const MAX_IP = 5;
const MAX_RAZEM = 60;

const proby = new Map<string, number[]>();

function swieze(klucz: string, teraz = Date.now()): number[] {
  const t = (proby.get(klucz) ?? []).filter((x) => teraz - x < OKNO_MS);
  if (t.length) proby.set(klucz, t); else proby.delete(klucz);
  return t;
}

const kluczIp = (ip: string) => 'ip:' + ip;
const RAZEM = 'razem';

// Ile minut do odblokowania (0 = można próbować).
export function blokada(ip: string): number {
  const teraz = Date.now();
  let do_ = 0;
  for (const [k, max] of [[kluczIp(ip), MAX_IP], [RAZEM, MAX_RAZEM]] as const) {
    const t = swieze(k, teraz);
    if (t.length >= max) do_ = Math.max(do_, t[t.length - max] + OKNO_MS - teraz);
  }
  return do_ > 0 ? Math.ceil(do_ / 60e3) : 0;
}

export function nieudane(ip: string) {
  const teraz = Date.now();
  for (const k of [kluczIp(ip), RAZEM]) proby.set(k, [...swieze(k, teraz), teraz]);
  if (proby.size > 10000) for (const k of [...proby.keys()]) swieze(k, teraz); // sprzątanie
}

export function udane(ip: string) {
  proby.delete(kluczIp(ip));
}

// IP klienta: za Caddy z nagłówka X-Forwarded-For (Caddy nadpisuje wartość od klienta), inaczej adres połączenia.
export function ipKlienta(request: Request, clientAddress: string): string {
  const xff = request.headers.get('x-forwarded-for');
  return xff ? xff.split(',').pop()!.trim() : clientAddress;
}
