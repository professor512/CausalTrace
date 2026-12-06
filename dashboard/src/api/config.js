// Client configuration from Vite env vars (CT-3.3.3). Put local values in
// dashboard/.env.local (git-ignored via *.local):
//
//   VITE_API_BASE_URL   default "/api": the dev server proxies /api -> the
//                       FastAPI app (vite.config.js), so no CORS setup needed
//   VITE_API_KEY        one of the keys in the API's API_KEYS
//
// Note: anything prefixed VITE_ is compiled into the browser bundle. That
// is fine for this local developer tool; don't deploy a build with a real key.
export function readConfig(env = import.meta.env ?? {}) {
  return {
    baseURL: env.VITE_API_BASE_URL || '/api',
    apiKey: env.VITE_API_KEY || '',
  }
}
