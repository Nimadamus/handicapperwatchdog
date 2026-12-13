// Cloudflare Pages Function for api.handicapperwatchdog.com: every /api/* request goes to the shared core.
import { handle } from '../../../backend/core.mjs';
export const onRequest = (ctx) => handle(ctx.request, { ...ctx.env, KV: ctx.env.HWD }, { fetch: (...a) => fetch(...a), waitUntil: task => ctx.waitUntil(task) });
