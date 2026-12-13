import type { APIRoute } from 'astro';
import { findRunningJob } from '../../server/runner';
import { startReeval, rerunAfter } from '../../server/reeval';

export const prerender = false;

export const POST: APIRoute = async ({ request }) => {
  try {
    const { id, reason } = await request.json();
    if (!id) return new Response(JSON.stringify({ ok: false, error: 'Brak id' }), { status: 400 });
    const existing = findRunningJob('reeval', id);
    if (existing) {
      rerunAfter.set(id, reason);
      return new Response(JSON.stringify({ ok: true, jobId: existing.id, alreadyRunning: true, queued: true }), {
        headers: { 'content-type': 'application/json' },
      });
    }
    const jobId = startReeval(id, reason);
    return new Response(JSON.stringify({ ok: true, jobId }), {
      headers: { 'content-type': 'application/json' },
    });
  } catch (e: any) {
    return new Response(JSON.stringify({ ok: false, error: e.message }), { status: 500 });
  }
};
