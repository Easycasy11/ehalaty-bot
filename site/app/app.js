// إحالاتي — Telegram Mini App.
//
// Identity comes from Telegram's initData and is checked in the database
// (public.bot_webapp_auth), which is the only place holding the derived signing
// key. The page never trusts initDataUnsafe, and the session token it gets back
// is what the later reads use.
//
// Speed: the last payload is kept in localStorage, so a returning member sees
// their numbers before the network answers, then the screen is refreshed in the
// background. Only the open tab is rendered, and the ads list draws the first
// screenful first.
const SUPABASE_URL = "https://stblxvucvidmbdmqhcnj.supabase.co";
const SUPABASE_KEY = "sb_publishable_42Em3hb5EXIFT3wBV0begw_uD121G6R";
const BOT_URL = "https://t.me/EhalatyaiBot";
const TOKEN_KEY = "ehalaty_app_token";
const CACHE_KEY = "ehalaty_app_cache_v2";
const CACHE_MAX_AGE = 6 * 60 * 60 * 1000;   // a cached view older than this is not shown first
const FIRST_PAGE = 12;                       // cards drawn before the rest follows

const tg = (window.Telegram && window.Telegram.WebApp) || null;

// Some in-app webviews refuse localStorage outright. Reading it must never be
// what breaks the page, so every access goes through here.
const store = {
  get(key) { try { return localStorage.getItem(key); } catch (e) { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* ignore */ } },
  del(key) { try { localStorage.removeItem(key); } catch (e) { /* ignore */ } },
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => Number(n || 0).toLocaleString("en-US");
const refHref = (ref) => {
  const v = String(ref || "").trim();
  if (!v) return BOT_URL;
  return /^https?:\/\//i.test(v) ? v : "https://t.me/" + v.replace(/^@/, "");
};

// ---- Telegram shell: theme, colours, viewport -------------------------------
const THEME_VARS = {
  bg_color: "--bg",
  secondary_bg_color: "--card",
  text_color: "--text",
  hint_color: "--muted",
  link_color: "--accent",
  button_color: "--accent",
  button_text_color: "--accent-text",
};

function applyTheme() {
  const scheme = (tg && tg.colorScheme) || (window.matchMedia
    && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  document.documentElement.dataset.scheme = scheme === "light" ? "light" : "dark";
  const params = (tg && tg.themeParams) || {};
  for (const key of Object.keys(THEME_VARS)) {
    const value = params[key];
    if (value) document.documentElement.style.setProperty(THEME_VARS[key], value);
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta && params.bg_color) meta.setAttribute("content", params.bg_color);
}

if (tg) {
  applyTheme();
  try { tg.ready(); } catch (e) { /* older clients */ }
  try { tg.expand(); } catch (e) { /* older clients */ }
  try { if (tg.setHeaderColor) tg.setHeaderColor("secondary_bg_color"); } catch (e) { /* ignore */ }
  try { if (tg.setBackgroundColor) tg.setBackgroundColor("bg_color"); } catch (e) { /* ignore */ }
  try { if (tg.disableVerticalSwipes) tg.disableVerticalSwipes(); } catch (e) { /* ignore */ }
  try { if (tg.onEvent) tg.onEvent("themeChanged", applyTheme); } catch (e) { /* ignore */ }
} else {
  applyTheme();
}

const haptic = (kind) => {
  if (!tg || !tg.HapticFeedback) return;
  try { tg.HapticFeedback[kind](); } catch (e) { /* ignore */ }
};

// Telegram sends initData on the WebApp object. The #initdata= form is only a
// transport for testing outside Telegram: the value still has to carry a valid
// signature, so it cannot be faked by editing the URL.
function initData() {
  const fromTg = (tg && tg.initData) || "";
  if (fromTg) return fromTg;
  const m = location.hash.match(/initdata=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function rpc(fn, body) {
  const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      apikey: SUPABASE_KEY,
      Authorization: `Bearer ${SUPABASE_KEY}`,
    },
    body: JSON.stringify(body || {}),
  });
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
  if (!res.ok) {
    const msg = (data && (data.message || data.hint || data.details)) || text || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

// ---- cache: the last screen, so a returning member never waits -------------
function readCache() {
  try {
    const raw = store.get(CACHE_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw);
    if (!saved || !saved.data || !saved.data.ok) return null;
    if (Date.now() - (saved.at || 0) > CACHE_MAX_AGE) return null;
    return saved.data;
  } catch (e) { return null; }
}

function writeCache(data) {
  store.set(CACHE_KEY, JSON.stringify({ at: Date.now(), data }));
}

function dropCache() {
  store.del(CACHE_KEY);
}

let state = { token: "", data: null, tab: "ads", shown: FIRST_PAGE };

function toast(text) {
  const old = document.querySelector(".toast");
  if (old) old.remove();
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function showError(message, hint, retry, code) {
  $("tabs").hidden = true;
  $("main").innerHTML = `<div class="error"><span class="ic">⚠️</span>${esc(message)}`
    + `${hint ? `<div class="note">${esc(hint)}</div>` : ""}`
    + `${code ? `<div class="note" style="opacity:.7;font-size:11px">${esc(code)}</div>` : ""}`
    + `${retry ? '<div class="retry"><button class="open" id="again">جرّب تاني</button></div>' : ""}</div>`;
  const again = $("again");
  if (again) again.addEventListener("click", () => location.reload());
}

function head(me) {
  if (!me) return;
  $("name").textContent = me.name || "عضو";
  $("name").title = me.name || "";
  $("code").textContent = me.member_code ? `عضو ${me.member_code}` : "";
  $("avatar").textContent = (me.name || "إ").trim().charAt(0);
  $("points").textContent = num(me.points);
}

function adCard(a) {
  const left = Number(a.slots_left || 0);
  const total = Number(a.slots_total || 1);
  const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((left / total) * 100))) : 0;
  const action = a.mine
    ? '<span class="mine">إعلانك — مش هتقدر تستلم مكافأته</span>'
    : a.claimed
      ? '<span class="mine">مستلم قبل كده</span>'
      : `<a class="open" href="${esc(refHref(a.ref))}" target="_blank" rel="noopener">افتح</a>`;
  return `
    <article class="card ad">
      <div class="t">
        <span>${esc(a.title)}</span>
        ${a.mine ? '<span class="tag">إعلانك</span>' : ""}
      </div>
      <div class="task">${esc(a.task || "")}</div>
      <div class="foot">
        <div>
          <div class="reward">${num(a.reward)} نقطة</div>
          <div class="slots">متبقي ${num(left)}/${num(total)}${a.owner ? " · " + esc(a.owner) : ""}</div>
          <div class="bar-slots"><i style="width:${pct}%"></i></div>
        </div>
        ${action}
      </div>
    </article>`;
}

function adsTab(data) {
  const ads = data.ads || [];
  const mine = ads.filter((a) => a.mine);
  const doable = ads.filter((a) => !a.mine && !a.claimed && a.slots_left > 0);
  const seen = ads.filter((a) => !a.mine && a.claimed);
  const first = doable.slice(0, state.shown);
  const more = doable.length - first.length;

  return `
    <h2>مهام تعملها <span class="n">${doable.length ? num(doable.length) : ""}</span></h2>
    ${first.length
      ? first.map(adCard).join("")
      : `<div class="empty"><span class="ic">📭</span>مفيش مهام متاحة دلوقتي.<br>أول ما حد ينشر إعلان هيظهر هنا.</div>`}
    ${more > 0 ? `<button class="more" id="more">شوف ${num(more)} مهمة كمان</button>` : ""}
    ${seen.length ? `<h3>عملتها قبل كده</h3>${seen.slice(0, 5).map(adCard).join("")}` : ""}
    ${mine.length ? `<h3>إعلاناتك (${num(mine.length)})</h3>${mine.map(adCard).join("")}` : ""}
    <div class="note">الإعلانات بتتحدث أول ما تفتح التطبيق. النشر والاستلام من جوه البوت.</div>`;
}

function meTab(data) {
  const me = data.me || {};
  const link = `${BOT_URL}?start=${encodeURIComponent(me.invite_code || "")}`;
  return `
    <h2>رصيدي</h2>
    <div class="card">
      <div class="t"><span>${num(me.points)} نقطة</span></div>
      <div class="task">النقاط بتتحوّل لك لما صاحب الإعلان يوافق على إثباتك.</div>
    </div>
    <h2>لينك الإحالة</h2>
    <div class="card">
      <div class="task" style="direction:ltr;text-align:left;word-break:break-all;-webkit-line-clamp:2">${esc(link)}</div>
      <div class="foot">
        <span class="slots">كل صاحب يسجّل ويعمل أول مهمة = نقطة في ترتيبك</span>
        <a class="open" href="${esc(link)}" target="_blank" rel="noopener">شارك</a>
      </div>
    </div>
    <div class="note">نشر إعلان جديد، واستلام الإثباتات، وشراء النقاط — كلها من جوه البوت.</div>`;
}

function topTab(data) {
  const rows = data.top || [];
  if (!rows.length) return `<div class="empty"><span class="ic">🏆</span>الترتيب فاضي لسه.</div>`;
  return `<h2>أعلى الأعضاء</h2><div class="card">${rows.map((r) => `
    <div class="row ${r.mine ? "me" : ""} ${r.place === 1 ? "top1" : ""}">
      <span class="place">${r.place}</span>
      <span class="nm" dir="auto">${esc(r.name || "عضو")} <small>#${esc(r.member_code || "")}</small></span>
      <span class="val">${num(r.points)}</span>
    </div>`).join("")}</div>`;
}

function contestTab(data) {
  const rows = data.contest || [];
  const w = data.contest_window || {};
  const left = w.days_left != null ? `${w.days_left} يوم` : "";
  return `
    <h2>مسابقة الإحالات</h2>
    <div class="card">
      <div class="task">الدعوة بتتحسب لما صاحبها يكمّل أول مهمة.${left ? ` باقي ${esc(left)}.` : ""}</div>
    </div>
    ${rows.length ? `<div class="card">${rows.map((r) => `
      <div class="row ${r.mine ? "me" : ""} ${r.place === 1 ? "top1" : ""}">
        <span class="place">${r.place}</span>
        <span class="nm" dir="auto">${esc(r.name || "عضو")} <small>#${esc(r.member_code || "")}</small></span>
        <span class="val">${num(r.invites)}</span>
      </div>`).join("")}</div>`
      : `<div class="empty"><span class="ic">🎯</span>مفيش حد دخل الترتيب لسه.<br>ادعي أصحابك — أول مهمة لكل واحد بتعدّ لك.</div>`}
    <div class="note">الترتيب بيتحدث مع كل موافقة على أول مهمة.</div>`;
}

function buyTab(data) {
  const packs = data.packs || [];
  return `
    <h2>شراء نقاط بالنجوم</h2>
    <div class="card">
      ${packs.map((p) => `
        <div class="row pack">
          <span class="p">${num(p.points)} نقطة</span>
          <span class="s">${num(p.stars)} ⭐</span>
        </div>`).join("")}
    </div>
    <div class="card">
      <div class="task">الشراء بيتم من جوه البوت بالنجوم، والنقاط بتنزل في رصيدك على طول بعد الدفع.</div>
      <div class="foot"><span></span><a class="open" href="${BOT_URL}" target="_blank" rel="noopener">افتح البوت</a></div>
    </div>
    <div class="note">النجوم بتتحاسب من تيليجرام على حسابك.</div>`;
}

const TABS = { ads: adsTab, me: meTab, top: topTab, contest: contestTab, buy: buyTab };

function render() {
  const data = state.data;
  if (!data) return;
  head(data.me);
  $("main").innerHTML = TABS[state.tab](data);
  $("tabs").hidden = false;
  for (const b of $("tabs").querySelectorAll("button")) {
    b.classList.toggle("on", b.dataset.tab === state.tab);
  }
  const more = $("more");
  if (more) {
    more.addEventListener("click", () => {
      state.shown += FIRST_PAGE * 2;
      haptic("impactOccurred");
      render();
    });
  }
}

$("tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-tab]");
  if (!btn || btn.dataset.tab === state.tab) return;
  state.tab = btn.dataset.tab;
  haptic("selectionChanged");
  render();
  window.scrollTo({ top: 0 });
});

async function refresh(token, quiet) {
  try {
    const data = await rpc("bot_webapp_data", { p_token: token });
    if (!data || !data.ok) throw new Error((data && data.error) || "session");
    state.token = token;
    state.data = data;
    writeCache(data);
    render();
    return true;
  } catch (err) {
    if (!quiet) throw err;
    return false;
  }
}

async function boot() {
  // 1. Paint the last screen immediately when there is one.
  const cached = readCache();
  const saved = store.get(TOKEN_KEY) || "";
  if (cached) {
    state.data = cached;
    render();
  }

  // 2. Then talk to the server.
  try {
    if (saved) {
      const ok = await refresh(saved, true);
      if (ok) return;
      store.del(TOKEN_KEY);
    }
    const idata = initData();
    if (!idata) {
      if (cached) return toast("افتح التطبيق من جوه تيليجرام لتحديث الأرقام.");
      return showError("افتح التطبيق من جوه تيليجرام.", "من البوت: اضغط زر «التطبيق».", false,
                       "no_init_data");
    }
    // One call: it checks the signature and returns the payload in the same
    // round trip. If the database has not got bot_webapp_open yet, fall back to
    // the two older calls so an older deploy still opens.
    let data = null;
    let token = "";
    try {
      const opened = await rpc("bot_webapp_open", { p_init_data: idata });
      if (opened && opened.ok) { data = opened; token = opened.token || ""; }
      else if (opened && opened.error) {
        if (cached) return toast(opened.message || "مش قادر أتحقق من حسابك دلوقتي.");
        return showError("مش قادر أفتح حسابك في التطبيق.", opened.message || "", true,
                         opened.error);
      }
    } catch (e) { /* older database: use the two-step path below */ }
    if (!data) {
      const auth = await rpc("bot_webapp_auth", { p_init_data: idata });
      if (!auth || !auth.ok) {
        if (cached) return toast((auth && auth.message) || "مش قادر أتحقق من حسابك دلوقتي.");
        return showError("مش قادر أفتح حسابك في التطبيق.", (auth && auth.message) || "", true,
                         (auth && auth.error) || "");
      }
      token = auth.token;
      data = await rpc("bot_webapp_data", { p_token: token });
      if (!data || !data.ok) {
        if (cached) return toast("الجلسة محتاجة تحديث — اقفل التطبيق وافتحه من البوت.");
        return showError("الجلسة انتهت.", "اقفل التطبيق وافتحه تاني من البوت.", true);
      }
    }
    if (token) store.set(TOKEN_KEY, token);
    state.token = token;
    state.data = data;
    writeCache(data);
    render();
  } catch (err) {
    if (state.data) return toast("مش قادر أحدّث الأرقام دلوقتي — دي آخر نسخة.");
    dropCache();
    showError("حصلت مشكلة وأنا بفتح التطبيق.",
      String(err && err.message ? err.message : err), true);
  }
}

boot();
