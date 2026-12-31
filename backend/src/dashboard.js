// The /dashboard page. Static HTML; data comes from /stats with the admin token,
// which the page asks for once and keeps in this browser's localStorage.
// Reviews are user-written, so they are only ever inserted with textContent.
// (No backticks or dollar-brace in here: this is a template literal.)

export const DASHBOARD_HTML = String.raw`<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DesktopWidgets dashboard</title>
<style>
  :root {
    color-scheme: dark;
    --page: #0b0b0d; --panel: #17181c; --panel-2: #1f2026; --hover: #25272e;
    --line: rgba(255,255,255,.08); --line-2: rgba(255,255,255,.14);
    --txt: #efeff2; --txt2: #a3a5ad; --txt3: #73757d;
    --blue: #338ced; --blue-soft: rgba(51,140,237,.16); --map-empty: #24262d; --map-low: #1b3a63;
    --good: #0aac23; --good-text: #53c556; --good-soft: rgba(10,172,35,.16);
    --star: #f2b33d; --warn-text: #f2b33d;
    --grid: #2a2b31; --axis: #47484f;
    --shadow: 0 1px 0 rgba(255,255,255,.04) inset, 0 8px 24px rgba(0,0,0,.25);
  }
  @media (prefers-color-scheme: light) {
    :root {
      color-scheme: light;
      --page: #f6f6f8; --panel: #ffffff; --panel-2: #f3f3f6; --hover: #ececf1;
      --line: rgba(11,11,11,.08); --line-2: rgba(11,11,11,.14);
      --txt: #18191c; --txt2: #5f616a; --txt3: #8a8c94;
      --blue: #257de0; --blue-soft: rgba(37,125,224,.12); --map-empty: #e9eaee; --map-low: #cce3fd;
      --good: #0aac23; --good-text: #006c10; --good-soft: rgba(10,172,35,.12);
      --star: #c98a06; --warn-text: #a86a12;
      --grid: #ececef; --axis: #c2c2c7;
      --shadow: 0 1px 2px rgba(0,0,0,.04), 0 8px 24px rgba(0,0,0,.05);
    }
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: var(--page); color: var(--txt); }
  body { font: 14px/1.45 "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, sans-serif;
         -webkit-font-smoothing: antialiased; }
  main { max-width: 1280px; margin: 0 auto; padding: 24px 16px 64px; }
  button, input { font: inherit; color: inherit; }
  .muted { color: var(--txt2); }
  .faint { color: var(--txt3); }
  .num { font-variant-numeric: tabular-nums; }

  /* Header */
  header { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin-bottom: 22px; }
  .brand { display: flex; align-items: center; gap: 12px; margin-right: auto; }
  .logo { width: 38px; height: 38px; border-radius: 11px; background: var(--blue);
          display: grid; place-items: center; box-shadow: var(--shadow); }
  .logo svg { width: 20px; height: 20px; }
  .brand h1 { font-size: 20px; margin: 0; letter-spacing: -.01em; }
  .brand p { margin: 0; font-size: 12px; color: var(--txt2); }
  .pill { display: inline-flex; align-items: center; gap: 8px; padding: 6px 12px; border-radius: 999px;
          background: var(--panel); border: 1px solid var(--line); font-size: 12px; color: var(--txt2); }
  .btn { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 7px 14px;
         cursor: pointer; display: inline-flex; align-items: center; gap: 8px; }
  .btn:hover { background: var(--hover); }
  .btn.primary { background: var(--blue); border-color: transparent; color: #fff; font-weight: 600; }
  .btn svg { width: 14px; height: 14px; }

  .live { width: 8px; height: 8px; border-radius: 50%; background: var(--good); flex: none;
          box-shadow: 0 0 0 0 rgba(10,172,35,.55); animation: live 2s infinite; }
  @keyframes live { 70% { box-shadow: 0 0 0 7px rgba(10,172,35,0); } 100% { box-shadow: 0 0 0 0 rgba(10,172,35,0); } }
  @media (prefers-reduced-motion: reduce) { .live, .pulse { animation: none !important; } }

  /* Cards and grid */
  .grid { display: grid; gap: 16px; }
  .kpis { grid-template-columns: repeat(6, minmax(0, 1fr)); margin-bottom: 16px; }
  .split { grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); margin-bottom: 16px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 18px 20px;
          min-width: 0; box-shadow: var(--shadow); }
  .card-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
  .card-head h2 { font-size: 15px; margin: 0; font-weight: 600; }
  .card-head .sub { font-size: 12px; color: var(--txt3); }
  .card-head .tools { margin-left: auto; display: flex; gap: 6px; flex-wrap: wrap; }
  @media (max-width: 1100px) { .kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
  @media (max-width: 900px) { .split { grid-template-columns: minmax(0, 1fr); } }
  @media (max-width: 560px) { .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

  /* KPI tiles */
  .kpi .label { display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--txt2); }
  .kpi .value { font-size: 32px; font-weight: 650; letter-spacing: -.02em; margin-top: 6px;
                font-variant-numeric: tabular-nums; line-height: 1.1; }
  .kpi .value small { font-size: 15px; font-weight: 500; color: var(--txt2); margin-left: 4px; }
  .kpi .note { font-size: 12px; color: var(--txt3); margin-top: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kpi.hero { background: linear-gradient(160deg, var(--good-soft), transparent 60%), var(--panel); }
  .delta { color: var(--good-text); font-weight: 600; }

  /* Segmented controls */
  .seg { display: inline-flex; background: var(--panel-2); border: 1px solid var(--line); border-radius: 10px; padding: 2px; }
  .seg button { border: 0; background: transparent; padding: 5px 11px; border-radius: 8px; cursor: pointer;
                font-size: 12px; color: var(--txt2); }
  .seg button[aria-pressed="true"] { background: var(--panel); color: var(--txt); box-shadow: 0 1px 2px rgba(0,0,0,.2); }

  /* Map */
  .map-card { display: flex; flex-direction: column; }
  .map-wrap { position: relative; flex: 1; display: flex; align-items: center; }
  #map { width: 100%; height: auto; aspect-ratio: 960 / 470; display: block; }
  #map path { fill: var(--map-empty); stroke: var(--panel); stroke-width: .7; vector-effect: non-scaling-stroke; }
  #map path.has { cursor: pointer; }
  #map path:hover, #map path:focus { stroke: var(--txt); stroke-width: 1.4; outline: none; }
  #map .pulse { fill: var(--good); stroke: var(--panel); stroke-width: 2; vector-effect: non-scaling-stroke;
                pointer-events: none; }
  #map .ring { fill: none; stroke: var(--good); stroke-width: 2; vector-effect: non-scaling-stroke; pointer-events: none;
               transform-box: fill-box; transform-origin: center; animation: ring 2.2s ease-out infinite; }
  @keyframes ring { from { transform: scale(.6); opacity: .9; } to { transform: scale(2.6); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { #map .ring { animation: none; opacity: 0; } }
  .legend { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; color: var(--txt3); font-size: 12px; margin-top: 10px; }
  .legend .ramp { width: 140px; height: 8px; border-radius: 4px; background: linear-gradient(90deg, var(--map-low), var(--blue)); }
  .legend .sw { width: 10px; height: 10px; border-radius: 3px; background: var(--map-empty); display: inline-block; }
  .legend .gd { width: 10px; height: 10px; border-radius: 50%; background: var(--good); display: inline-block; }

  /* Lists with bars */
  .rows { display: grid; gap: 2px; }
  .r { display: grid; grid-template-columns: minmax(0, 1fr) 80px 42px; gap: 10px; align-items: center;
       padding: 6px 8px; border-radius: 8px; }
  .r:hover { background: var(--panel-2); }
  .r .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .r .track { display: block; height: 6px; background: var(--panel-2); border-radius: 3px; overflow: hidden; }
  .r .fill { display: block; height: 100%; background: var(--blue); border-radius: 0 3px 3px 0; min-width: 3px; }
  .r .fill.good { background: var(--good); }
  .r .n { text-align: right; color: var(--txt2); font-variant-numeric: tabular-nums; }
  .tag { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 999px; margin-left: 6px;
         background: var(--blue-soft); color: var(--blue); vertical-align: 1px; }
  .empty { color: var(--txt3); padding: 10px 8px; }
  .split-side { display: grid; gap: 16px; align-content: start; }

  /* Column chart */
  #installs { width: 100%; height: 220px; display: block; }
  #installs .col { fill: var(--blue); }
  #installs .col:hover, #installs .hit:hover + .col { filter: brightness(1.15); }
  #installs .grid-l { stroke: var(--grid); stroke-width: 1; }
  #installs .base { stroke: var(--axis); stroke-width: 1; }
  #installs text { fill: var(--txt3); font-size: 11px; }

  /* People table */
  .toolbar { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
  .search { flex: 1 1 220px; min-width: 0; background: var(--panel-2); border: 1px solid var(--line); border-radius: 10px;
            padding: 8px 12px; }
  .search:focus { outline: 2px solid var(--blue); outline-offset: -1px; }
  .table-wrap { overflow-x: auto; margin: 0 -8px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 820px; }
  th { text-align: left; font-weight: 600; color: var(--txt3); font-size: 12px; padding: 8px; border-bottom: 1px solid var(--line); white-space: nowrap; }
  td { padding: 9px 8px; border-bottom: 1px solid var(--line); vertical-align: middle; white-space: nowrap; }
  tr.person { cursor: pointer; }
  tr.person:hover td { background: var(--panel-2); }
  tr.detail td { background: var(--panel-2); white-space: normal; }
  .status { display: inline-flex; align-items: center; gap: 7px; }
  .sdot { width: 8px; height: 8px; border-radius: 50%; background: var(--txt3); opacity: .5; flex: none; }
  .sdot.on { background: var(--good); opacity: 1; }
  .sdot.recent { background: var(--blue); opacity: .9; }
  .on-text { color: var(--good-text); font-weight: 600; }
  .id { font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px; color: var(--txt3); }
  .ver { font-variant-numeric: tabular-nums; }
  .ver.old { color: var(--warn-text); }
  .chips { display: flex; gap: 4px; flex-wrap: nowrap; }
  .chip { font-size: 11px; padding: 2px 7px; border-radius: 6px; background: var(--panel-2); border: 1px solid var(--line); color: var(--txt2); }
  .stars { color: var(--star); letter-spacing: 1px; }
  .stars .off { color: var(--line-2); }
  .more { margin-top: 12px; text-align: center; }
  .review-text { white-space: pre-wrap; overflow-wrap: anywhere; margin: 4px 0 0; }

  /* Reviews */
  .reviews { display: grid; gap: 10px; max-height: 760px; overflow-y: auto; padding-right: 4px; align-content: start; }
  .review { background: var(--panel-2); border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
  .review .meta { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; font-size: 12px; color: var(--txt3); }
  .review p { margin: 6px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; }
  .review p.none { color: var(--txt3); font-style: italic; }
  .big-rating { display: flex; align-items: baseline; gap: 10px; margin-bottom: 10px; }
  .big-rating b { font-size: 36px; letter-spacing: -.02em; }

  .kind { border-radius: 99px; padding: 2px 9px; font-weight: 600; color: var(--txt); background: var(--line); }
  .kind.problem { background: #eb626333; }
  .kind.idea { background: #3d8bfd33; }

  /* Login */
  #login { max-width: 440px; margin: 10vh auto 0; }
  #login form { display: flex; gap: 8px; margin-top: 14px; }
  #login input { flex: 1; min-width: 0; background: var(--panel-2); border: 1px solid var(--line); border-radius: 10px; padding: 9px 12px; }
  .error { color: #eb6263; margin-top: 10px; min-height: 1.4em; font-size: 13px; }

  #tip { position: fixed; pointer-events: none; background: var(--panel); border: 1px solid var(--line-2);
         border-radius: 10px; padding: 7px 10px; font-size: 12px; display: none; z-index: 9; box-shadow: var(--shadow); max-width: 280px; }
  #tip b { display: block; font-size: 13px; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
</style>
</head>
<body>
<main>
  <section id="login" class="card" hidden>
    <div class="brand"><div class="logo"><svg viewBox="0 0 20 20" fill="#fff"><rect x="2" y="2" width="7" height="7" rx="2"/><rect x="11" y="2" width="7" height="7" rx="2"/><rect x="2" y="11" width="7" height="7" rx="2"/><rect x="11" y="11" width="7" height="7" rx="2" opacity=".55"/></svg></div>
      <div><h1>DesktopWidgets</h1><p>Admin dashboard</p></div></div>
    <p class="muted" style="margin:16px 0 0">Enter the ADMIN_TOKEN you set with <code>wrangler secret put</code>.
      It is kept in this browser only.</p>
    <form id="login-form">
      <input id="token" type="password" autocomplete="current-password" placeholder="Admin token" required>
      <button class="btn primary" type="submit">Open dashboard</button>
    </form>
    <div class="error" id="error"></div>
  </section>

  <section id="stats" hidden>
    <header>
      <div class="brand"><div class="logo"><svg viewBox="0 0 20 20" fill="#fff"><rect x="2" y="2" width="7" height="7" rx="2"/><rect x="11" y="2" width="7" height="7" rx="2"/><rect x="2" y="11" width="7" height="7" rx="2"/><rect x="11" y="11" width="7" height="7" rx="2" opacity=".55"/></svg></div>
        <div><h1>DesktopWidgets</h1><p>Who uses your app, where, and what they think</p></div></div>
      <span class="pill"><span class="live"></span><span id="updated">Live</span></span>
      <button class="btn" id="refresh" title="Refresh now"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9"/><path d="M13.5 2.5v3h-3"/></svg>Refresh</button>
      <button class="btn" id="logout">Forget token</button>
    </header>

    <div class="grid kpis">
      <div class="card kpi hero"><div class="label"><span class="live"></span>Online now</div>
        <div class="value" id="k-online">-</div><div class="note" id="k-online-note">app open in the last 15 min</div></div>
      <div class="card kpi"><div class="label">Active today</div><div class="value" id="k-today">-</div><div class="note">opened the app today</div></div>
      <div class="card kpi"><div class="label">This week</div><div class="value" id="k-7d">-</div><div class="note">active in the last 7 days</div></div>
      <div class="card kpi"><div class="label">This month</div><div class="value" id="k-30d">-</div><div class="note">active in the last 30 days</div></div>
      <div class="card kpi"><div class="label">Installs</div><div class="value" id="k-installs">-</div><div class="note" id="k-new">-</div></div>
      <div class="card kpi"><div class="label">Rating</div><div class="value" id="k-rating">-</div><div class="note" id="k-rating-note">no reviews yet</div></div>
    </div>

    <div class="grid split">
      <div class="card map-card">
        <div class="card-head"><h2>Where people are</h2><span class="sub" id="map-sub"></span>
          <div class="tools">
            <div class="seg" role="group" aria-label="Map shows">
              <button data-metric="online" aria-pressed="false">Online now</button>
              <button data-metric="active_30d" aria-pressed="true">Active 30 days</button>
              <button data-metric="installs" aria-pressed="false">All installs</button>
            </div>
            <div class="seg" role="group" aria-label="Map area">
              <button data-zoom="world" aria-pressed="true">World</button>
              <button data-zoom="europe" aria-pressed="false">Europe</button>
            </div>
          </div></div>
        <div class="map-wrap"><svg id="map" role="img" aria-label="World map of users per country"></svg></div>
        <div class="legend"><span class="sw"></span>None <span id="legend-min" style="margin-left:8px">1</span><span class="ramp"></span><span id="legend-max">-</span>
          <span style="margin-left:12px" class="gd"></span>Someone online now</div>
      </div>
      <div class="split-side">
        <div class="card">
          <div class="card-head"><h2>Online now</h2><span class="sub" id="online-sub"></span></div>
          <div class="rows" id="online-list"></div>
        </div>
        <div class="card">
          <div class="card-head"><h2>Top countries</h2><span class="sub">active in the last 30 days</span></div>
          <div class="rows" id="countries"></div>
        </div>
      </div>
    </div>

    <div class="grid split">
      <div class="card">
        <div class="card-head"><h2>New installs</h2><span class="sub" id="installs-sub">last 30 days</span></div>
        <svg id="installs" role="img" aria-label="New installs per day, last 30 days"></svg>
        <table class="sr" id="installs-table"></table>
      </div>
      <div class="card">
        <div class="card-head"><h2>Versions</h2><span class="sub">active in the last 30 days</span></div>
        <div class="rows" id="versions"></div>
      </div>
    </div>

    <div class="card" style="margin-bottom:16px">
      <div class="card-head"><h2>New Year show</h2><span class="sub" id="show-sub"></span>
        <div class="tools"><button class="btn" id="replay" title="Everyone on 1.1.26 or later sees the whole show again, the next time it is New Year">Show it to everyone again</button></div></div>
      <p class="faint" id="replay-note" style="font-size:12px;margin:0 0 8px"></p>
      <div class="rows" id="show-list"></div>
      <h3 class="faint" style="font-size:12px;font-weight:600;margin:18px 0 4px">Who saw it</h3>
      <div class="table-wrap"><table id="show-who" style="min-width:560px">
        <thead><tr><th>Who</th><th>Country</th><th>Version</th><th>Show</th><th>Thanks cat</th><th>Battle</th><th>Last seen</th></tr></thead>
        <tbody></tbody></table></div>
    </div>

    <div class="card" style="margin-bottom:16px">
      <div class="card-head"><h2>People</h2><span class="sub" id="people-sub"></span></div>
      <div class="toolbar">
        <input class="search" id="search" type="search" placeholder="Search country, version or id" aria-label="Search people">
        <div class="seg" role="group" aria-label="Show">
          <button data-who="all" aria-pressed="true">Everyone</button>
          <button data-who="online" aria-pressed="false">Online</button>
          <button data-who="week" aria-pressed="false">This week</button>
          <button data-who="reviewed" aria-pressed="false">Reviewed</button>
          <button data-who="unreviewed" aria-pressed="false">No review yet</button>
        </div>
      </div>
      <div class="table-wrap"><table id="people">
        <thead><tr><th>Status</th><th>Who</th><th>Country</th><th>Version</th><th>Widgets</th><th>Theme</th><th>Review</th><th>First seen</th></tr></thead>
        <tbody></tbody></table></div>
      <div class="more"><button class="btn" id="more" hidden>Show more</button></div>
    </div>

    <div class="card" style="margin-bottom:16px">
      <div class="card-head"><h2>Feedback</h2><span class="sub" id="messages-sub"></span>
        <div class="tools"><div class="seg" role="group" aria-label="Feedback shown">
          <button data-msg="all" aria-pressed="true">All</button>
          <button data-msg="problem" aria-pressed="false">Problems</button>
          <button data-msg="idea" aria-pressed="false">Ideas</button>
          <button data-msg="other" aria-pressed="false">Other</button>
        </div></div></div>
      <div class="reviews" id="messages"></div>
    </div>

    <div class="grid split">
      <div class="card">
        <div class="card-head"><h2>Reviews</h2><span class="sub" id="reviews-sub"></span>
          <div class="tools"><div class="seg" role="group" aria-label="Reviews shown">
            <button data-rev="all" aria-pressed="true">All</button>
            <button data-rev="text" aria-pressed="false">With a comment</button>
            <button data-rev="low" aria-pressed="false">3 stars or less</button>
          </div></div></div>
        <div class="reviews" id="reviews"></div>
      </div>
      <div class="split-side">
        <div class="card">
          <div class="card-head"><h2>Ratings</h2></div>
          <div class="big-rating"><b id="avg">-</b><span class="stars" id="avg-stars"></span></div>
          <div class="rows" id="ratings"></div>
        </div>
        <div class="card">
          <div class="card-head"><h2>Widgets in use</h2><span class="sub" id="w-sub"></span></div>
          <div class="rows" id="widget-use"></div>
        </div>
        <div class="card">
          <div class="card-head"><h2>Themes</h2></div>
          <div class="rows" id="themes"></div>
        </div>
      </div>
    </div>
    <p class="faint" style="font-size:12px;margin-top:18px">Countries come from Cloudflare; IP addresses are never stored. "Who" is a short, anonymous install id.</p>
  </section>
</main>
<div id="tip" role="tooltip"></div>
<script>
(function () {
  var KEY = 'dw-admin-token';
  var data = null, metric = 'active_30d', zoom = 'world', who = 'all', rev = 'all', msg = 'all', shown = 50;
  var regionNames = null;
  try { regionNames = new Intl.DisplayNames(undefined, { type: 'region' }); } catch (e) {}
  var SVGNS = 'http://www.w3.org/2000/svg';

  function el(id) { return document.getElementById(id); }
  function make(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function token() { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } }
  function setToken(v) { try { v ? localStorage.setItem(KEY, v) : localStorage.removeItem(KEY); } catch (e) {} }
  function fmt(n) { return (n || 0).toLocaleString(); }
  function countryName(code) {
    if (!code || code === 'XX' || code === 'T1') return 'Unknown';
    try { return (regionNames && regionNames.of(code)) || code; } catch (e) { return code; }
  }
  function vkey(v) { return String(v || '').split('.').map(function (x) { return ('000' + (parseInt(x, 10) || 0)).slice(-4); }).join('.'); }
  function ago(iso) {
    if (!iso) return 'never';
    var t = Date.parse(iso.length <= 10 ? iso + 'T12:00:00Z' : iso);
    var s = Math.max(0, (Date.parse(data.now) - t) / 1000);
    if (iso.length <= 10) {                       // a date only
      var days = Math.floor(s / 86400);
      return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days < 30 ? days + ' days ago' : new Date(t).toLocaleDateString();
    }
    if (s < 3600) return Math.max(1, Math.round(s / 60)) + ' min ago';
    if (s < 86400) return Math.round(s / 3600) + ' h ago';
    var d = Math.round(s / 86400);
    return d === 1 ? 'yesterday' : d < 30 ? d + ' days ago' : new Date(t).toLocaleDateString();
  }
  function stars(n) {
    var s = make('span', 'stars'); s.setAttribute('aria-label', n + ' out of 5');
    s.appendChild(document.createTextNode('\u2605'.repeat(n)));
    s.appendChild(make('span', 'off', '\u2605'.repeat(5 - n)));
    return s;
  }

  // Tooltip (hover and keyboard focus)
  var tip = el('tip');
  function showTip(e, title, line) {
    tip.textContent = ''; tip.appendChild(make('b', null, title)); if (line) tip.appendChild(make('span', null, line));
    tip.style.display = 'block';
    var r = e.target.getBoundingClientRect();
    var x = (e.clientX || r.right) + 14, y = (e.clientY || r.top) + 14;
    tip.style.left = Math.max(8, Math.min(x, innerWidth - tip.offsetWidth - 8)) + 'px';
    tip.style.top = Math.min(y, innerHeight - tip.offsetHeight - 8) + 'px';
  }
  function hideTip() { tip.style.display = 'none'; }
  function hover(node, title, line) {
    node.addEventListener('mousemove', function (e) { showTip(e, title, line); });
    node.addEventListener('focus', function (e) { showTip(e, title, line); });
    node.addEventListener('mouseleave', hideTip); node.addEventListener('blur', hideTip);
  }

  function rows(container, items, opts) {
    opts = opts || {};
    container.textContent = '';
    if (!items.length) { container.appendChild(make('div', 'empty', opts.empty || 'No data yet.')); return; }
    var max = Math.max.apply(null, items.map(function (r) { return r.value; })) || 1;
    items.forEach(function (it) {
      var row = make('div', 'r'); row.tabIndex = 0;
      var name = make('span', 'name', it.label);
      if (it.tag) name.appendChild(make('span', 'tag', it.tag));
      var track = make('span', 'track'), fill = make('span', 'fill' + (opts.good ? ' good' : ''));
      fill.style.width = (100 * it.value / max) + '%'; track.appendChild(fill);
      row.appendChild(name); row.appendChild(track); row.appendChild(make('span', 'n', fmt(it.value)));
      var pct = opts.total ? ' (' + Math.round(100 * it.value / opts.total) + '%)' : '';
      hover(row, it.label, fmt(it.value) + ' ' + (opts.unit || '') + pct);
      container.appendChild(row);
    });
  }

  // ── Map ─────────────────────────────────────────────
  var map = null;
  var EUROPE = '445 52 140 96';
  function loadMap() {
    return fetch('/map.json').then(function (r) { return r.json(); }).then(function (m) { map = m; })
      .catch(function () { map = { viewBox: '0 0 960 470', paths: {} }; });
  }
  // A marker goes in the middle of a country's largest piece (so France sits in
  // France, not halfway to French Guiana).
  function anchor(d) {
    var best = null;
    d.split('M').forEach(function (part) {
      var nums = part.match(/-?\d+(\.\d+)?/g); if (!nums || nums.length < 4) return;
      var x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
      for (var i = 0; i + 1 < nums.length; i += 2) {
        var x = +nums[i], y = +nums[i + 1];
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
      var area = (x1 - x0) * (y1 - y0);
      if (!best || area > best.area) best = { area: area, x: (x0 + x1) / 2, y: (y0 + y1) / 2 };
    });
    return best;
  }
  function drawMap() {
    var svg = el('map'); svg.textContent = '';
    svg.setAttribute('viewBox', zoom === 'europe' ? EUROPE : map.viewBox);
    var byCode = {};
    (data.countries || []).forEach(function (c) { byCode[c.country] = c; });
    var max = 0;
    Object.keys(byCode).forEach(function (k) { max = Math.max(max, byCode[k][metric] || 0); });
    el('legend-max').textContent = fmt(max);
    var markers = [];
    Object.keys(map.paths).forEach(function (code) {
      var p = document.createElementNS(SVGNS, 'path');
      p.setAttribute('d', map.paths[code]);
      var c = byCode[code], n = c ? (c[metric] || 0) : 0;
      if (n > 0) {
        var share = Math.round(18 + 82 * Math.sqrt(n / max));
        p.style.fill = 'color-mix(in oklab, var(--blue) ' + share + '%, var(--map-low))';
      }
      if (c) {
        p.setAttribute('class', 'has'); p.setAttribute('tabindex', '0');
        var line = fmt(c.installs) + ' installs \u00b7 ' + fmt(c.active_30d) + ' active this month' +
                   (c.online ? ' \u00b7 ' + fmt(c.online) + ' online now' : '');
        p.setAttribute('aria-label', countryName(code) + ': ' + line);
        hover(p, countryName(code), line);
        if (c.online) markers.push(map.paths[code]);
      }
      svg.appendChild(p);
    });
    var scale = zoom === 'europe' ? 0.16 : 1;
    markers.forEach(function (d) {
      var a = anchor(d); if (!a) return;
      var ring = document.createElementNS(SVGNS, 'circle'); ring.setAttribute('class', 'ring');
      ring.setAttribute('cx', a.x); ring.setAttribute('cy', a.y); ring.setAttribute('r', 6 * scale);
      var dot = document.createElementNS(SVGNS, 'circle'); dot.setAttribute('class', 'pulse');
      dot.setAttribute('cx', a.x); dot.setAttribute('cy', a.y); dot.setAttribute('r', 4.5 * scale);
      svg.appendChild(ring); svg.appendChild(dot);
    });
    var label = { online: 'shaded by people online now', active_30d: 'shaded by active users (30 days)', installs: 'shaded by all installs' };
    el('map-sub').textContent = label[metric];
  }

  // ── New installs per day (single series: no legend) ──
  function drawInstalls() {
    var svg = el('installs'); svg.textContent = '';
    var W = svg.clientWidth || 700, H = 220, padL = 30, padB = 24, padT = 10;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    var counts = {}; (data.daily || []).forEach(function (d) { counts[d.day] = d.n; });
    var days = [], end = new Date(data.now);
    for (var i = 29; i >= 0; i--) {
      var t = new Date(end.getTime() - i * 864e5); var key = t.toISOString().slice(0, 10);
      days.push({ key: key, date: t, n: counts[key] || 0 });
    }
    var total = days.reduce(function (s, d) { return s + d.n; }, 0);
    el('installs-sub').textContent = fmt(total) + ' in the last 30 days';
    var max = Math.max(1, Math.max.apply(null, days.map(function (d) { return d.n; })));
    var step = Math.max(1, Math.ceil(max / 4)), top = step * Math.ceil(max / step);
    var plotH = H - padB - padT, plotW = W - padL - 4, band = plotW / days.length;
    function y(v) { return padT + plotH - plotH * v / top; }
    for (var g = 0; g <= top; g += step) {
      var gl = document.createElementNS(SVGNS, 'line');
      gl.setAttribute('class', g === 0 ? 'base' : 'grid-l');
      gl.setAttribute('x1', padL); gl.setAttribute('x2', W - 4); gl.setAttribute('y1', y(g)); gl.setAttribute('y2', y(g));
      svg.appendChild(gl);
      var tx = document.createElementNS(SVGNS, 'text'); tx.textContent = g;
      tx.setAttribute('x', padL - 8); tx.setAttribute('y', y(g) + 4); tx.setAttribute('text-anchor', 'end');
      svg.appendChild(tx);
    }
    var bw = Math.min(24, Math.max(3, band - 4));
    days.forEach(function (d, i) {
      var cx = padL + band * i + band / 2;
      if (d.n > 0) {
        var h = plotH * d.n / top, x = cx - bw / 2, yy = padT + plotH - h, r = Math.min(4, bw / 2, h);
        var col = document.createElementNS(SVGNS, 'path'); col.setAttribute('class', 'col');
        col.setAttribute('d', 'M' + x + ',' + (yy + h) + 'V' + (yy + r) + 'Q' + x + ',' + yy + ' ' + (x + r) + ',' + yy +
                               'H' + (x + bw - r) + 'Q' + (x + bw) + ',' + yy + ' ' + (x + bw) + ',' + (yy + r) + 'V' + (yy + h) + 'Z');
        svg.appendChild(col);
      }
      var hit = document.createElementNS(SVGNS, 'rect'); hit.setAttribute('class', 'hit');
      hit.setAttribute('x', padL + band * i); hit.setAttribute('y', padT); hit.setAttribute('width', band);
      hit.setAttribute('height', plotH); hit.setAttribute('fill', 'transparent'); hit.setAttribute('tabindex', '0');
      hover(hit, d.date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }),
            fmt(d.n) + ' new install' + (d.n === 1 ? '' : 's'));
      svg.appendChild(hit);
      if ((i % 7 === 0 && days.length - 1 - i >= 3) || i === days.length - 1) {
        var lab = document.createElementNS(SVGNS, 'text');
        lab.textContent = d.date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
        lab.setAttribute('x', cx); lab.setAttribute('y', H - 6); lab.setAttribute('text-anchor', 'middle');
        svg.appendChild(lab);
      }
    });
    var table = el('installs-table'); table.textContent = '';
    var hr = table.insertRow(); hr.insertCell().textContent = 'Day'; hr.insertCell().textContent = 'New installs';
    days.forEach(function (d) { var tr = table.insertRow(); tr.insertCell().textContent = d.key; tr.insertCell().textContent = d.n; });
  }

  // ── People ──────────────────────────────────────────
  var WIDGET_NAMES = { today: 'Today', media: 'Media', steam: 'Steam', notes: 'Notes', stats: 'Stats' };
  function widgetChips(w) {
    var box = make('div', 'chips');
    if (!w) { box.appendChild(make('span', 'faint', '-')); return box; }
    if (w.folders) box.appendChild(make('span', 'chip', w.folders + ' folder' + (w.folders === 1 ? '' : 's')));
    if (w.stacks) box.appendChild(make('span', 'chip', 'Tabs'));
    if (w.file_widgets) box.appendChild(make('span', 'chip', 'Files'));
    Object.keys(WIDGET_NAMES).forEach(function (k) { if (w[k]) box.appendChild(make('span', 'chip', WIDGET_NAMES[k])); });
    var sh = w.show;
    if (sh && sh.new_year) {
      var said = { yes: 'Feedback', no: 'No thanks', esc: 'Esc' }[sh.thanks];
      var chip = make('span', 'chip', 'Show ' + sh.new_year + (sh.show === 'stopped' ? ' (stopped)' : '') +
                      (said ? ' \u00b7 ' + said : '') + (sh.rating ? ' ' + sh.rating + '\u2605' : '') +
                      (sh.battle ? ' \u00b7 battle ' + sh.battle : ''));
      chip.title = 'How the New Year show went';
      box.appendChild(chip);
    }
    return box;
  }

  // ── New Year show: who saw it and how they answered ─
  function drawShow() {
    var people = data.people || [], year = 0;
    people.forEach(function (p) { var sh = p.widgets && p.widgets.show; if (sh && sh.new_year > year) year = sh.new_year; });
    var seen = people.filter(function (p) { var sh = p.widgets && p.widgets.show; return sh && sh.new_year === year; })
                     .map(function (p) { return p.widgets.show; });
    function n(test) { return seen.filter(test).length; }
    el('show-sub').textContent = year ? year + ' \u00b7 ' + fmt(seen.length) + ' of ' + fmt(people.length) + ' people saw it' +
      ' \u00b7 only people on 1.1.24 or later report this' : 'only people on 1.1.24 or later report this';
    el('replay-note').textContent = data.replay ? 'Shown to everyone again ' + data.replay + ' time' + (data.replay === 1 ? '' : 's') +
      ' (apps on 1.1.26 or later, within a few minutes while it is New Year).' : '';
    rows(el('show-list'), year ? [
      { label: 'Saw the show', value: seen.length },
      { label: 'Watched it to the end', value: n(function (s) { return s.show === 'whole'; }) },
      { label: 'Stopped it early (Esc)', value: n(function (s) { return s.show === 'stopped'; }) },
      { label: 'Said yes to feedback', value: n(function (s) { return s.thanks === 'yes'; }) },
      { label: 'Said no thanks', value: n(function (s) { return s.thanks === 'no'; }) },
      { label: 'Closed the question (Esc)', value: n(function (s) { return s.thanks === 'esc'; }) },
      { label: 'Won the battle', value: n(function (s) { return s.battle === 'won'; }) },
      { label: 'Left the battle', value: n(function (s) { return s.battle === 'left'; }) },
    ] : [], { total: seen.length, unit: 'people', empty: 'Nobody has seen the show yet.' });

    // and who: each install by its anonymous id, with how it went for them
    var body = document.querySelector('#show-who tbody'); body.textContent = '';
    var who = people.filter(function (p) { var sh = p.widgets && p.widgets.show; return sh && sh.new_year === year; })
                    .sort(function (a, b) { return (b.last_online || b.last_seen || '') < (a.last_online || a.last_seen || '') ? -1 : 1; });
    if (!who.length) {
      var tr0 = body.insertRow(); var td0 = tr0.insertCell(); td0.colSpan = 7; td0.className = 'empty'; td0.textContent = 'Nobody yet.';
    }
    who.forEach(function (p) {
      var sh = p.widgets.show, tr = body.insertRow();
      tr.insertCell().appendChild(make('span', 'id', p.who));
      tr.insertCell().textContent = countryName(p.country);
      tr.insertCell().appendChild(make('span', 'ver', p.version ? 'v' + p.version : '?'));
      tr.insertCell().textContent = { whole: 'To the end', stopped: 'Stopped (Esc)' }[sh.show] || '-';
      tr.insertCell().textContent = ({ yes: 'Feedback', no: 'No thanks', esc: 'Closed (Esc)' }[sh.thanks] || '-') +
                                    (sh.rating ? ' ' + sh.rating + '\u2605' : '');
      tr.insertCell().textContent = { won: 'Won', left: 'Left' }[sh.battle] || '-';
      tr.insertCell().appendChild(p.online ? make('span', 'on-text', 'Online') : make('span', 'muted', ago(p.last_online || p.last_seen)));
    });
  }
  function peopleFiltered() {
    var q = el('search').value.trim().toLowerCase();
    var weekAgo = new Date(Date.parse(data.now) - 7 * 864e5).toISOString().slice(0, 10);
    return (data.people || []).filter(function (p) {
      if (who === 'online' && !p.online) return false;
      if (who === 'week' && p.last_seen < weekAgo) return false;
      if (who === 'reviewed' && !p.reviews) return false;
      if (who === 'unreviewed' && p.reviews) return false;
      if (!q) return true;
      return (countryName(p.country) + ' ' + p.country + ' ' + p.version + ' ' + p.who + ' ' +
              ((p.widgets && p.widgets.theme) || '')).toLowerCase().indexOf(q) >= 0;
    });
  }
  function drawPeople() {
    var latest = (data.versions || []).map(function (v) { return v.version; }).sort(function (a, b) { return vkey(b) < vkey(a) ? -1 : 1; })[0];
    var list = peopleFiltered();
    var all = data.people || [];
    var reviewed = all.filter(function (p) { return p.reviews; }).length;
    el('people-sub').textContent = fmt(list.length) + ' shown \u00b7 ' + fmt(all.filter(function (p) { return p.online; }).length) +
      ' online \u00b7 ' + fmt(reviewed) + ' left a review';
    var body = document.querySelector('#people tbody'); body.textContent = '';
    if (!list.length) {
      var tr0 = body.insertRow(); var td0 = tr0.insertCell(); td0.colSpan = 8; td0.className = 'empty'; td0.textContent = 'Nobody matches.';
    }
    list.slice(0, shown).forEach(function (p) {
      var tr = body.insertRow(); tr.className = 'person'; tr.tabIndex = 0;
      var st = make('span', 'status');
      var recent = !p.online && p.last_seen >= new Date(Date.parse(data.now) - 864e5).toISOString().slice(0, 10);
      st.appendChild(make('span', 'sdot' + (p.online ? ' on' : recent ? ' recent' : '')));
      st.appendChild(p.online ? make('span', 'on-text', 'Online') : make('span', 'muted', ago(p.last_online || p.last_seen)));
      tr.insertCell().appendChild(st);
      tr.insertCell().appendChild(make('span', 'id', p.who));
      tr.insertCell().textContent = countryName(p.country);
      var v = make('span', 'ver' + (latest && vkey(p.version) < vkey(latest) ? ' old' : ''), p.version ? 'v' + p.version : '?');
      if (latest && vkey(p.version) < vkey(latest)) v.title = 'Not on the latest version (' + latest + ')';
      tr.insertCell().appendChild(v);
      tr.insertCell().appendChild(widgetChips(p.widgets));
      tr.insertCell().textContent = (p.widgets && p.widgets.theme) || '-';
      var rc = tr.insertCell();
      if (p.reviews) { rc.appendChild(stars(p.rating)); if (p.reviews > 1) rc.appendChild(make('span', 'faint', ' \u00d7' + p.reviews)); }
      else rc.appendChild(make('span', 'faint', 'No review yet'));
      tr.insertCell().appendChild(make('span', 'muted', ago(p.first_seen)));
      // Click: the review and dates underneath.
      function toggle() {
        var next = tr.nextSibling;
        if (next && next.className === 'detail') { next.remove(); return; }
        var d = document.createElement('tr'); d.className = 'detail';
        var cell = d.insertCell(); cell.colSpan = 8;
        var meta = make('div', 'muted', 'First seen ' + p.first_seen + ' \u00b7 last seen ' + p.last_seen +
                        (p.last_online ? ' \u00b7 last heartbeat ' + new Date(p.last_online).toLocaleString() : ''));
        cell.appendChild(meta);
        if (p.reviews) {
          var line = make('div'); line.style.marginTop = '8px';
          line.appendChild(stars(p.rating));
          line.appendChild(make('span', 'faint', '  ' + new Date(p.reviewed_at).toLocaleString()));
          cell.appendChild(line);
          cell.appendChild(make('p', 'review-text', p.review || 'No comment'));
        }
        tr.after(d);
      }
      tr.addEventListener('click', toggle);
      tr.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    });
    el('more').hidden = list.length <= shown;
    el('more').textContent = 'Show more (' + fmt(list.length - shown) + ')';
  }

  // ── Feedback from Settings ──────────────────────────
  function drawMessages() {
    var box = el('messages'); box.textContent = '';
    var all = data.messages || [], kinds = { problem: 'Problem', idea: 'Idea', other: 'Other' };
    var items = all.filter(function (m) { return msg === 'all' || m.kind === msg; });
    el('messages-sub').textContent = fmt(all.length) + ' latest';
    if (!items.length) { box.appendChild(make('div', 'empty', 'No feedback here yet.')); return; }
    items.forEach(function (m) {
      var item = make('div', 'review'); var meta = make('div', 'meta');
      meta.appendChild(make('span', 'kind ' + m.kind, kinds[m.kind] || m.kind));
      [ago(m.created_at), countryName(m.country), 'v' + (m.version || '?'), m.os].forEach(function (part) {
        if (part) meta.appendChild(make('span', null, part)); });
      meta.appendChild(make('span', 'id', m.who || ''));
      item.appendChild(meta);
      item.appendChild(make('p', null, m.text));
      box.appendChild(item);
    });
  }

  // ── Reviews ─────────────────────────────────────────
  function drawReviews() {
    var box = el('reviews'); box.textContent = '';
    var items = (data.recent_feedback || []).filter(function (f) {
      return rev === 'all' || (rev === 'text' && f.text) || (rev === 'low' && f.rating <= 3);
    });
    el('reviews-sub').textContent = fmt((data.recent_feedback || []).length) + ' latest';
    if (!items.length) { box.appendChild(make('div', 'empty', 'No reviews here yet.')); return; }
    items.forEach(function (f) {
      var item = make('div', 'review'); var meta = make('div', 'meta');
      meta.appendChild(stars(f.rating));
      meta.appendChild(make('span', null, ago(f.created_at)));
      meta.appendChild(make('span', null, countryName(f.country)));
      meta.appendChild(make('span', null, 'v' + (f.version || '?')));
      meta.appendChild(make('span', 'id', f.who || ''));
      item.appendChild(meta);
      item.appendChild(f.text ? make('p', null, f.text) : make('p', 'none', 'No comment'));
      box.appendChild(item);
    });
  }

  function render() {
    var t = data.totals || {};
    el('k-online').textContent = fmt(t.online_now);
    el('k-online-note').textContent = (data.online_countries || []).slice(0, 3).map(function (c) {
      return countryName(c.country) + ' ' + c.n; }).join(' \u00b7 ') || 'nobody right now';
    el('k-today').textContent = fmt(t.active_today);
    el('k-7d').textContent = fmt(t.active_7d);
    el('k-30d').textContent = fmt(t.active_30d);
    el('k-installs').textContent = fmt(t.installs);
    var kn = el('k-new'); kn.textContent = '';
    kn.appendChild(make('span', 'delta', '+' + fmt(t.new_7d))); kn.appendChild(document.createTextNode(' this week'));

    var ratings = data.ratings || [], count = 0, sum = 0;
    ratings.forEach(function (r) { count += r.n; sum += r.n * r.rating; });
    var avg = count ? sum / count : 0;
    var kr = el('k-rating'); kr.textContent = '';
    if (count) { kr.appendChild(document.createTextNode(avg.toFixed(1))); kr.appendChild(make('small', null, '/ 5')); }
    else kr.textContent = '-';
    el('k-rating-note').textContent = count ? fmt(count) + ' reviews \u00b7 ' +
      Math.round(100 * (t.reviewers || 0) / Math.max(1, t.installs)) + '% of people reviewed' : 'no reviews yet';
    el('avg').textContent = count ? avg.toFixed(1) : '-';
    var as = el('avg-stars'); as.textContent = ''; if (count) as.appendChild(stars(Math.round(avg)));
    var byRating = {}; ratings.forEach(function (r) { byRating[r.rating] = r.n; });
    rows(el('ratings'), count ? [5, 4, 3, 2, 1].map(function (r) { return { label: r + ' star' + (r > 1 ? 's' : ''), value: byRating[r] || 0 }; }) : [],
         { total: count, unit: 'reviews', empty: 'No reviews yet.' });

    var online = (data.online_countries || []).map(function (c) { return { label: countryName(c.country), value: c.n }; });
    el('online-sub').textContent = fmt(t.online_now) + ' people';
    rows(el('online-list'), online.slice(0, 8), { good: true, unit: 'online', empty: 'Nobody is online right now.' });
    var countries = (data.countries || []).filter(function (c) { return c.active_30d > 0; })
      .map(function (c) { return { label: countryName(c.country), value: c.active_30d }; });
    rows(el('countries'), countries.slice(0, 8), { total: t.active_30d, unit: 'active' });

    var vs = (data.versions || []).slice().sort(function (a, b) { return vkey(b.version) < vkey(a.version) ? -1 : 1; });
    rows(el('versions'), vs.map(function (v, i) { return { label: 'v' + (v.version || '?'), value: v.installs, tag: i === 0 ? 'latest' : '' }; }),
         { total: t.active_30d, unit: 'people' });

    var w = data.widgets || { users: 0, uses: {}, themes: [] };
    var names = { folders: 'Apps', stacks: 'App tabs', file_widgets: 'Files', media: 'Media player', today: 'Today', steam: 'Steam',
                  stats: 'System stats', notes: 'Notes' };
    el('w-sub').textContent = w.users ? w.avg_folders.toFixed(1) + ' app folders, ' + Math.round(w.avg_apps) + ' apps on average' : '';
    rows(el('widget-use'), w.users ? Object.keys(names).map(function (k) { return { label: names[k], value: (w.uses || {})[k] || 0 }; })
         .sort(function (a, b) { return b.value - a.value; }) : [], { total: w.users, unit: 'people' });
    rows(el('themes'), (w.themes || []).slice(0, 8).map(function (th) { return { label: th.name, value: th.n }; }), { total: w.users, unit: 'people' });

    if (map) drawMap();
    drawInstalls();
    drawShow();
    drawPeople();
    drawMessages();
    drawReviews();
    el('updated').textContent = 'Live \u00b7 updated ' + new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  function load() {
    var tok = token();
    if (!tok) { el('login').hidden = false; el('stats').hidden = true; return; }
    fetch('/stats', { headers: { Authorization: 'Bearer ' + tok } }).then(function (r) {
      if (r.status === 401) { setToken(''); el('error').textContent = 'That token is not right.'; throw new Error('auth'); }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (json) {
      return (map ? Promise.resolve() : loadMap()).then(function () { return json; });
    }).then(function (json) {
      data = json; el('login').hidden = true; el('stats').hidden = false; el('error').textContent = ''; render();
    }).catch(function (err) {
      el('login').hidden = false; el('stats').hidden = true;
      if (err.message !== 'auth') el('error').textContent = 'Could not load stats (' + err.message + ').';
    });
  }

  setInterval(function () { if (data && !document.hidden) load(); }, 60000);   // keep "Online now" fresh
  addEventListener('resize', function () { if (data) drawInstalls(); });

  function segment(attr, set) {
    Array.prototype.forEach.call(document.querySelectorAll('[' + attr + ']'), function (b) {
      b.addEventListener('click', function () {
        set(b.getAttribute(attr));
        Array.prototype.forEach.call(document.querySelectorAll('[' + attr + ']'), function (o) { o.setAttribute('aria-pressed', String(o === b)); });
      });
    });
  }
  segment('data-metric', function (v) { metric = v; if (data && map) drawMap(); });
  segment('data-zoom', function (v) { zoom = v; if (data && map) drawMap(); });
  segment('data-who', function (v) { who = v; shown = 50; if (data) drawPeople(); });
  segment('data-msg', function (v) { msg = v; if (data) drawMessages(); });
  segment('data-rev', function (v) { rev = v; if (data) drawReviews(); });
  el('search').addEventListener('input', function () { shown = 50; if (data) drawPeople(); });
  el('more').addEventListener('click', function () { shown += 100; drawPeople(); });
  el('login-form').addEventListener('submit', function (e) {
    e.preventDefault(); setToken(el('token').value.trim()); el('token').value = ''; load();
  });
  el('logout').addEventListener('click', function () { setToken(''); data = null; load(); });
  el('refresh').addEventListener('click', load);
  el('replay').addEventListener('click', function () {
    if (!confirm('Show the New Year show to everyone again?\\n\\nEveryone on 1.1.26 or later sees all of it again: the joke, the show, the cat and the battle. This cannot be taken back.')) return;
    var b = el('replay'); b.disabled = true;
    fetch('/replay', { method: 'POST', headers: { Authorization: 'Bearer ' + token() } }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function () { load(); }).catch(function () { alert('That did not work. Try again in a moment.'); })
      .then(function () { b.disabled = false; });
  });
  load();
})();
</script>
</body>
</html>`;
