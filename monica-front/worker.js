// Static-only Worker — all API/WS calls go directly to api.monica.help
// (Cloudflare Workers strip cookies on same-zone subrequests, breaking auth)
export default {
  async fetch(request, env) {
    return env.ASSETS.fetch(request);
  },
};
