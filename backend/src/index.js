import { DASHBOARD_HTML } from "./dashboard.js";
import { MAP_PATHS, MAP_VIEWBOX } from "./worldmap.js";

// DesktopWidgets usage + feedback API (Cloudflare Worker, D1 database "DB").
//
//   POST /ping      {install_id, version, os}              -> {replay}
//   POST /replay    Authorization: Bearer <ADMIN_TOKEN>    -> {replay}: everyone sees the New Year show again
//   POST /feedback  {install_id, version, rating, text}    -> 204
//   POST /message   {install_id, version, os, kind, text}   -> 204
//   GET  /stats     Authorization: Bearer <ADMIN_TOKEN>    -> JSON summary
//   GET  /dashboard the stats page (asks for the admin token in the browser)
//   GET  /map.json  country outlines for the dashboard map
//
// The visitor's country comes from request.cf.country. The IP address is
// never read or stored.

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_FEEDBACK_PER_DAY = 3;
const MAX_MESSAGES_PER_DAY = 10;
const MESSAGE_KINDS = ["problem", "idea", "other"];

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (request.method === "POST" && url.pathname === "/ping") return await ping(request, env);
      if (request.method === "POST" && url.pathname === "/feedback") return await feedback(request, env);
      if (request.method === "POST" && url.pathname === "/message") return await message(request, env);
      if (request.method === "GET" && url.pathname === "/stats") return await stats(request, env);
      if (request.method === "POST" && url.pathname === "/replay") return await replayAgain(request, env);
      if (request.method === "GET" && url.pathname === "/map.json") {
        // Country outlines for the dashboard map (public shape data, no user data).
        return Response.json({ viewBox: MAP_VIEWBOX, paths: MAP_PATHS },
                             { headers: { "Cache-Control": "public, max-age=86400" } });
      }
      if (request.method === "GET" && (url.pathname === "/dashboard" || url.pathname === "/")) {
        return new Response(DASHBOARD_HTML, { headers: {
          "Content-Type": "text/html; charset=utf-8",
          // The page only talks to this Worker; nothing else may load or frame it.
          "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
          "Referrer-Policy": "no-referrer",
        } });
      }
      return new Response("Not found", { status: 404 });
    } catch (err) {
      return new Response("Bad request", { status: 400 });
    }
  },
};

function clean(value, max) {
  return String(value ?? "").replace(/[\u0000-\u001f]/g, " ").trim().slice(0, max);
}

async function readBody(request) {
  const body = await request.json();
  if (!UUID.test(body.install_id || "")) throw new Error("install_id");
  return body;
}

// Only these widget fields are stored, as numbers / true-false / a theme name.
const WIDGET_COUNTS = ["folders", "apps", "stacks", "file_widgets", "layouts"];
const WIDGET_FLAGS = ["notes", "stats", "media", "steam", "today"];

// How the New Year show went: only these words (and a year and a 1-5 rating).
const SHOW_EVENTS = { show: ["whole", "stopped"], thanks: ["yes", "no", "esc"], battle: ["won", "left"] };

function showEvents(raw) {
  if (!raw || typeof raw !== "object") return null;
  const year = Math.floor(Number(raw.new_year) || 0);
  if (year < 2026 || year > 2100) return null;
  const out = { new_year: year };
  for (const [k, words] of Object.entries(SHOW_EVENTS)) if (words.includes(raw[k])) out[k] = raw[k];
  const rating = Math.floor(Number(raw.rating) || 0);
  if (rating >= 1 && rating <= 5) out.rating = rating;
  return out;
}

function widgetSummary(raw, events) {
  if (!raw || typeof raw !== "object") return null;
  const out = {};
  for (const k of WIDGET_COUNTS) out[k] = Math.max(0, Math.min(10000, Math.floor(Number(raw[k]) || 0)));
  for (const k of WIDGET_FLAGS) out[k] = raw[k] === true;
  out.theme = clean(raw.theme, 30) || "Custom";
  const show = showEvents(events);
  if (show) out.show = show;
  return JSON.stringify(out);
}

async function ping(request, env) {
  const body = await readBody(request);
  const now = new Date().toISOString();
  const today = now.slice(0, 10);
  const country = request.cf?.country || "XX";
  await env.DB.prepare(
    `INSERT INTO installs (install_id, country, version, os, first_seen, last_seen, last_online, widgets)
     VALUES (?1, ?2, ?3, ?4, ?5, ?5, ?6, ?7)
     ON CONFLICT(install_id) DO UPDATE SET
       country = excluded.country, version = excluded.version, os = excluded.os,
       last_seen = excluded.last_seen, last_online = excluded.last_online,
       widgets = COALESCE(excluded.widgets, installs.widgets)`
  ).bind(body.install_id, country, clean(body.version, 20), clean(body.os, 40), today, now,
         widgetSummary(body.widgets, body.events)).run();
  // The reset switch: when this number goes up, every app (1.1.26 and later) plays the show again.
  return Response.json({ replay: await replayCount(env) });
}

// The settings table is made here on first use, so it needs no migration.
async function settings(env) {
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)").run();
}

async function replayCount(env) {
  try {
    const row = await env.DB.prepare("SELECT value FROM settings WHERE key = 'replay'").first();
    return Math.max(0, Math.floor(Number(row?.value) || 0));
  } catch (err) {
    return 0;                            // no settings table yet: never reset
  }
}

function admin(request, env) {
  const auth = request.headers.get("Authorization") || "";
  return !!env.ADMIN_TOKEN && auth === `Bearer ${env.ADMIN_TOKEN}`;
}

async function replayAgain(request, env) {
  if (!admin(request, env)) return new Response("Unauthorized", { status: 401 });
  await settings(env);
  await env.DB.prepare(
    `INSERT INTO settings (key, value) VALUES ('replay', '1')
     ON CONFLICT(key) DO UPDATE SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)`).run();
  return Response.json({ replay: await replayCount(env) });
}

// "Online now": a heartbeat in the last 15 minutes (the app sends one every 10).
const ONLINE_MINUTES = 15;

function widgetStats(rows) {
  const users = rows.length;
  const uses = { folders: 0, stacks: 0, file_widgets: 0, notes: 0, stats: 0, media: 0, steam: 0, today: 0 };
  const themes = {};
  let folders = 0, apps = 0;
  for (const row of rows) {
    let w;
    try { w = JSON.parse(row.widgets); } catch (e) { continue; }
    for (const k of ["folders", "stacks", "file_widgets"]) if (w[k] > 0) uses[k]++;
    for (const k of WIDGET_FLAGS) if (w[k]) uses[k]++;
    folders += w.folders || 0; apps += w.apps || 0;
    themes[w.theme || "Custom"] = (themes[w.theme || "Custom"] || 0) + 1;
  }
  return {
    users,
    uses,
    avg_folders: users ? folders / users : 0,
    avg_apps: users ? apps / users : 0,
    themes: Object.entries(themes).map(([name, n]) => ({ name, n })).sort((a, b) => b.n - a.n),
  };
}

async function feedback(request, env) {
  const body = await readBody(request);
  const rating = Number(body.rating);
  if (!Number.isInteger(rating) || rating < 1 || rating > 5) throw new Error("rating");
  const today = new Date().toISOString().slice(0, 10);
  const { n } = await env.DB.prepare(
    "SELECT COUNT(*) AS n FROM feedback WHERE install_id = ?1 AND created_at >= ?2"
  ).bind(body.install_id, today).first();
  if (n >= MAX_FEEDBACK_PER_DAY) return new Response(null, { status: 429 });
  await env.DB.prepare(
    `INSERT INTO feedback (install_id, version, country, rating, text, created_at)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6)`
  ).bind(body.install_id, clean(body.version, 20), request.cf?.country || "XX",
         rating, clean(body.text, 2000), new Date().toISOString()).run();
  return new Response(null, { status: 204 });
}

// Feedback written in Settings. Unlike a review it has no rating, and keeps its line breaks.
async function message(request, env) {
  const body = await readBody(request);
  const text = String(body.text ?? "").replace(/\r\n?/g, "\n").replace(/[\u0000-\u0009\u000b-\u001f]/g, " ").trim().slice(0, 4000);
  if (!MESSAGE_KINDS.includes(body.kind) || !text) throw new Error("message");
  const now = new Date().toISOString();
  const { n } = await env.DB.prepare(
    "SELECT COUNT(*) AS n FROM messages WHERE install_id = ?1 AND created_at >= ?2"
  ).bind(body.install_id, now.slice(0, 10)).first();
  if (n >= MAX_MESSAGES_PER_DAY) return new Response(null, { status: 429 });
  await env.DB.prepare(
    `INSERT INTO messages (install_id, version, os, country, kind, text, created_at)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`
  ).bind(body.install_id, clean(body.version, 20), clean(body.os, 40), request.cf?.country || "XX",
         body.kind, text, now).run();
  return new Response(null, { status: 204 });
}

async function stats(request, env) {
  if (!admin(request, env)) return new Response("Unauthorized", { status: 401 });
  const since = (days) => new Date(Date.now() - days * 864e5).toISOString().slice(0, 10);
  const all = (sql, ...args) => env.DB.prepare(sql).bind(...args).all().then((r) => r.results);
  const onlineSince = new Date(Date.now() - ONLINE_MINUTES * 6e4).toISOString();
  const [countries, versions, totals, ratings, recent, online, widgetRows, daily, people, reviewers, messages] =
    await Promise.all([
    all(`SELECT country, COUNT(*) AS installs,
                SUM(last_seen >= ?1) AS active_30d, SUM(last_online >= ?2) AS online
         FROM installs GROUP BY country ORDER BY installs DESC`, since(30), onlineSince),
    all(`SELECT version, COUNT(*) AS installs FROM installs
         WHERE last_seen >= ?1 GROUP BY version ORDER BY installs DESC`, since(30)),
    all(`SELECT COUNT(*) AS installs, SUM(last_seen >= ?1) AS active_7d,
                SUM(last_seen >= ?2) AS active_30d, SUM(last_seen >= ?3) AS active_today,
                SUM(first_seen >= ?1) AS new_7d FROM installs`, since(7), since(30), since(0)),
    all(`SELECT rating, COUNT(*) AS n FROM feedback GROUP BY rating ORDER BY rating`),
    all(`SELECT created_at, version, country, rating, text, substr(install_id, 1, 8) AS who FROM feedback
         ORDER BY created_at DESC LIMIT 60`),
    all(`SELECT country, COUNT(*) AS n FROM installs WHERE last_online >= ?1
         GROUP BY country ORDER BY n DESC`, onlineSince),
    all(`SELECT widgets FROM installs WHERE last_seen >= ?1 AND widgets IS NOT NULL
         LIMIT 20000`, since(30)),
    all(`SELECT first_seen AS day, COUNT(*) AS n FROM installs WHERE first_seen >= ?1
         GROUP BY first_seen ORDER BY first_seen`, since(29)),
    // One row per installation, most recently seen first, with its latest review.
    // Only a short, anonymous id leaves the database (never the full install id).
    all(`SELECT substr(i.install_id, 1, 8) AS who, i.country, i.version, i.first_seen, i.last_seen,
                i.last_online, i.widgets, f.rating, f.text AS review, f.created_at AS reviewed_at,
                (SELECT COUNT(*) FROM feedback x WHERE x.install_id = i.install_id) AS reviews
         FROM installs i
         LEFT JOIN feedback f ON f.id = (SELECT id FROM feedback y WHERE y.install_id = i.install_id
                                          ORDER BY created_at DESC LIMIT 1)
         ORDER BY COALESCE(i.last_online, i.last_seen) DESC LIMIT 1000`),
    all(`SELECT COUNT(DISTINCT install_id) AS n FROM feedback`),
    // Still works before migrations/0003_messages.sql was run.
    all(`SELECT created_at, version, os, country, kind, text, substr(install_id, 1, 8) AS who FROM messages
         ORDER BY created_at DESC LIMIT 200`).catch(() => []),
  ]);
  const onlineNow = online.reduce((sum, row) => sum + row.n, 0);
  for (const p of people) {
    p.online = !!p.last_online && p.last_online >= onlineSince;
    try { p.widgets = p.widgets ? JSON.parse(p.widgets) : null; } catch (e) { p.widgets = null; }
  }
  return Response.json({ now: new Date().toISOString(),
                         totals: { ...totals[0], online_now: onlineNow, reviewers: reviewers[0]?.n || 0 },
                         online_countries: online, countries, versions, ratings, recent_feedback: recent, messages,
                         daily, people, widgets: widgetStats(widgetRows), replay: await replayCount(env) });
}
