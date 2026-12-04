// extra-retry — force OpenCode to retry provider failures it would otherwise treat
// as terminal, when the error message matches a configurable set of patterns. The
// built-in patterns target transient failures (quota / rate-limit / throttle style);
// add your own via `patterns` to cover any provider error you want retried.
//
// It uses the V2 `retry` session hook, which runs after OpenCode classifies a
// provider failure and proposes a decision but before any retry is scheduled. When a
// pattern matches, we override that decision with { retry: true, delay }, where delay
// is exponential backoff (default: initial 5s, factor 2x, capped at 60s, 20% jitter).
//
// ---------------------------------------------------------------------------
// INSTALL
// ---------------------------------------------------------------------------
// Two ways — pick ONE (registering via `plugins` while the file also sits in the
// auto-load dir would load it twice).
//
// A) Auto-load, no options (configure with env vars below): drop this single file in
//      ~/.config/opencode/plugins/extra-retry.js     # global, every project
//      <project>/.opencode/plugins/extra-retry.js    # per project
//    OpenCode loads and watches it on save; no restart needed.
//
// B) With options: reference it from the `plugins` array in opencode.jsonc (global
//    ~/.config/opencode/opencode.jsonc or project ./opencode.jsonc):
//      {
//        "$schema": "https://opencode.ai/config.json",
//        "plugins": [
//          {
//            "package": "~/.config/opencode/plugins/extra-retry.js",
//            "options": {
//              "initialDelayMs": 5000,      // first retry delay (ms)
//              "factor": 2,                 // exponential multiplier per attempt
//              "maxDelayMs": 60000,         // ceiling on any single delay (ms)
//              "jitter": 0.2,               // +/- fraction of delay, 0..1
//              "patterns": [                // extra case-insensitive regexes (strings)
//                "my transient error",
//                "^5\\d\\d upstream$"        // matched against the error message
//              ]
//            }
//          }
//        ]
//      }
//
// ---------------------------------------------------------------------------
// CONFIG (env vars, used by auto-load method A; options in method B win if set)
//   RETRY_EXTRA_INITIAL_DELAY_MS  (default 5000)
//   RETRY_EXTRA_FACTOR            (default 2)
//   RETRY_EXTRA_MAX_DELAY_MS      (default 60000)
//   RETRY_EXTRA_JITTER            (default 0.2, fraction 0..1)
//   RETRY_EXTRA_PATTERNS          pipe-separated extra regex sources, e.g.
//                                 "quota exceeded|my transient error"
//
// ---------------------------------------------------------------------------
// WHY (recorded example) + CAVEAT
// ---------------------------------------------------------------------------
// Example this exists for — DashScope (Alibaba Model Studio). OpenCode logs only the
// message and error class `AI.Error.QuotaExceeded` (no HTTP status/headers/body):
//   Allocated quota exceeded, please increase your quota limit. For details, see: https://www.alibabacloud.com/help/en/model-studio/error-code#token-limit
// "quota exceeded" is not one of OpenCode's built-in retryable patterns, so unless the
// SDK marks the response isRetryable it is terminal — this hook flips it to retry.
//
// CAVEAT: OpenCode caps retries at RETRY_MAX_RETRIES = 5 (session/retry.ts). This hook
// can force a retry and set the delay but CANNOT raise that ceiling, so the session
// still gives up after ~5 attempts (~2 min of backoff) — not enough for a quota window
// that resets in minutes-to-hours. Source:
//   https://github.com/anomalyco/opencode/blob/e23586af/packages/opencode/src/session/retry.ts

import { Plugin } from "@opencode/plugin";

// Case-insensitive patterns matched against the provider error message. Defaults cover
// transient quota / rate-limit / throttle failures; extend via `patterns` / RETRY_EXTRA_PATTERNS.
const DEFAULT_PATTERNS = [
  /quota exceeded/i,
  /allocated quota/i,
  /increase your quota/i,
  /rate.?limit(ed)?(ing)?\b/i,
  /too many requests/i,
  /throttl/i,
  /429/,
  /token.?limit/i,
  /requests? per (minute|second|hour|day)/i,
  /rpm\b/i,
  /tpm\b/i,
];

function num(opt, env, fallback) {
  if (typeof opt === "number" && Number.isFinite(opt)) return opt;
  const fromEnv = process.env[env];
  if (fromEnv !== undefined && fromEnv !== "") {
    const parsed = Number(fromEnv);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
}

// delay for the retry that follows a failed `attempt` (1-based physical attempt).
// attempt 1 -> initialDelay, attempt 2 -> initialDelay*factor, ... capped at maxDelay.
function backoffDelay(attempt, cfg) {
  const exponent = Math.max(0, attempt - 1);
  let delay = cfg.initialDelayMs * Math.pow(cfg.factor, exponent);
  if (!Number.isFinite(delay) || delay < 0) delay = cfg.initialDelayMs;
  delay = Math.min(delay, cfg.maxDelayMs);
  if (cfg.jitter > 0) {
    const span = delay * cfg.jitter; // symmetric jitter within [delay*(1-j), delay*(1+j)]
    delay = delay - span + Math.random() * 2 * span;
    delay = Math.max(0, Math.min(delay, cfg.maxDelayMs));
  }
  return Math.round(delay);
}

function shouldRetry(event, patterns) {
  const message = event.error?.message ?? "";
  if (patterns.some((re) => re.test(message))) return true;
  if (event.error?.status === 429) return true; // explicit HTTP 429 is transient
  return false;
}

function compile(source) {
  return source instanceof RegExp ? source : new RegExp(source, "i");
}

export default Plugin.define({
  id: "extra-retry",
  async setup(ctx) {
    const o = ctx.options ?? {};
    const cfg = {
      initialDelayMs: num(o.initialDelayMs, "RETRY_EXTRA_INITIAL_DELAY_MS", 5_000),
      factor: num(o.factor, "RETRY_EXTRA_FACTOR", 2),
      maxDelayMs: num(o.maxDelayMs, "RETRY_EXTRA_MAX_DELAY_MS", 60_000),
      jitter: num(o.jitter, "RETRY_EXTRA_JITTER", 0.2),
    };

    const fromOptions = Array.isArray(o.patterns) ? o.patterns : [];
    const fromEnv = (process.env.RETRY_EXTRA_PATTERNS ?? "")
      .split("|")
      .map((s) => s.trim())
      .filter(Boolean);

    let patterns;
    try {
      patterns = [...DEFAULT_PATTERNS, ...fromOptions.map(compile), ...fromEnv.map(compile)];
    } catch (err) {
      console.error(`extra-retry: invalid pattern, using defaults: ${err?.message ?? err}`);
      patterns = [...DEFAULT_PATTERNS];
    }

    await ctx.session.hook("retry", (event) => {
      if (!shouldRetry(event, patterns)) return; // leave OpenCode's own decision untouched
      event.decision = { retry: true, delay: backoffDelay(event.attempt, cfg) };
    });
  },
});
