// إحالاتي — Telegram Mini App.
//
// Identity comes from Telegram's initData and is checked in the database
// (public.bot_webapp_auth), which is the only place holding the derived signing
// key. The page never trusts initDataUnsafe, and the session token it gets back
// is what every read and every write uses.
//
// Speed: the last payload is kept in localStorage, so a returning member sees
// their numbers before the network answers, then the screen is refreshed in the
// background. Only the open tab is rendered, and the ads list draws the first
// screenful first.
//
// Writes: publishing a listing and deciding on a claim both go through the
// member's session token and the same database functions the bot calls, so the
// fee, the minimums, the places and "the owner decides" stay in one place.
const SUPABASE_URL = "https://stblxvucvidmbdmqhcnj.supabase.co";
const SUPABASE_KEY = "sb_publishable_42Em3hb5EXIFT3wBV0begw_uD121G6R";
const BOT_URL = "https://t.me/EhalatyaiBot";
const TOKEN_KEY = "ehalaty_app_token";
const CACHE_KEY = "ehalaty_app_cache_v3";
const CACHE_MAX_AGE = 6 * 60 * 60 * 1000;
const FIRST_PAGE = 12;

// ---- the bot's three languages, in the app -------------------------------
// Arabic is what the app is written in. English and Russian come from
// i18n.json, written by site_i18n.py from the bot's own words: points, ad,
// task, reward, proof, claim, balance, referral link. Nothing here is invented
// for the app, and nothing promises money.
const LANG_KEY = "ehalaty_app_lang";
const LANGS = ["ar", "en", "ru"];
const RTL = { ar: "rtl", en: "ltr", ru: "ltr" };
const ARABIC = /[\u0600-\u06FF]/;
let I18N = { en: {}, ru: {}, patterns: { en: [], ru: [] } };

function langNow() {
  return LANGS.indexOf(state.lang) >= 0 ? state.lang : "ar";
}

async function loadI18n() {
  try {
    const res = await fetch("i18n.json", { cache: "no-cache" });
    if (!res.ok) return;
    const data = await res.json();
    if (data && data.en && data.ru) I18N = data;
  } catch (err) { /* Arabic stays; the app still works */ }
}

// One rendered string in the chosen language, or null when there is no word for
// it. A string the table does not carry stays as it is, which is the honest
// answer: no invented translation.
function trOne(text, lang) {
  if (!text || !lang || lang === "ar") return null;
  const table = I18N[lang] || {};
  if (Object.prototype.hasOwnProperty.call(table, text)) return table[text];
  const patterns = (I18N.patterns && I18N.patterns[lang]) || [];
  for (let i = 0; i < patterns.length; i += 1) {
    const re = new RegExp(patterns[i][0]);
    if (re.test(text)) return text.replace(re, patterns[i][1]);
  }
  return null;
}

// Translate what is already on the page: every text node that carries Arabic,
// then the placeholders and titles a member reads. Numbers, names and the
// member's own ad text never match the table, so they are left alone.
function translateDom(root) {
  const lang = langNow();
  if (lang === "ar" || !root) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (let i = 0; i < nodes.length; i += 1) {
    const node = nodes[i];
    const raw = node.nodeValue || "";
    const key = raw.trim();
    if (!key || !ARABIC.test(key)) continue;
    const out = trOne(key, lang);
    if (out != null) node.nodeValue = raw.replace(key, out);
  }
  const attrs = ["placeholder", "title", "aria-label"];
  const holders = root.querySelectorAll("[placeholder],[title],[aria-label]");
  for (let i = 0; i < holders.length; i += 1) {
    for (let a = 0; a < attrs.length; a += 1) {
      const value = holders[i].getAttribute(attrs[a]);
      if (!value || !ARABIC.test(value)) continue;
      const out = trOne(value.trim(), lang);
      if (out != null) holders[i].setAttribute(attrs[a], out);
    }
  }
}

// The language a member picked, applied to the page itself: direction first, so
// Russian and English read left to right, then the words.
function applyLang(lang) {
  state.lang = LANGS.indexOf(lang) >= 0 ? lang : "ar";
  store.set(LANG_KEY, state.lang);
  document.documentElement.lang = state.lang;
  document.documentElement.dir = RTL[state.lang];
  const row = $("langs");
  if (row) {
    for (const b of row.querySelectorAll("button")) {
      b.classList.toggle("on", b.dataset.lang === state.lang);
    }
  }
  translateDom(document.body);
}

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
// The app cannot take a photo of a channel, so the proof is sent where the bot
// already handles photos: one tap opens the bot on this listing and asks for it.
const claimLink = (id) => `${BOT_URL}?start=claim_${encodeURIComponent(String(id || ""))}`;
const shareLink = (id, title) => "https://t.me/share/url?url="
  + encodeURIComponent(claimLink(id))
  + "&text=" + encodeURIComponent(`مهمة على إحالاتي: ${title || ""}`);
const when = (iso) => {
  try {
    const d = new Date(iso);
    const locale = langNow() === "ar" ? "ar-EG" : (langNow() === "ru" ? "ru-RU" : "en-GB");
    return d.toLocaleString(locale, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  } catch (e) { return ""; }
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

// A weak network is the normal case on a phone in Egypt: a request that never
// answers must not leave the screen spinning. Reads get 15 seconds and one
// quiet retry; a write is never retried, because a second attempt could charge
// the member twice.
const RPC_TIMEOUT = 15000;
const READ_RPCS = { bot_webapp_data: 1, bot_webapp_me: 1, bot_webapp_suggest: 1,
                    bot_webapp_boosts: 1, bot_webapp_ledger: 1 };

async function rpc(fn, body, attempt) {
  const tries = attempt || 1;
  const ctl = typeof AbortController === "function" ? new AbortController() : null;
  const timer = ctl ? setTimeout(() => { try { ctl.abort(); } catch (e) { /* ignore */ } }, RPC_TIMEOUT) : null;
  let res;
  try {
    res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${fn}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        apikey: SUPABASE_KEY,
        Authorization: `Bearer ${SUPABASE_KEY}`,
      },
      body: JSON.stringify(body || {}),
      signal: ctl ? ctl.signal : undefined,
    });
  } catch (err) {
    if (timer) clearTimeout(timer);
    if (READ_RPCS[fn] && tries < 2) {
      await new Promise((done) => setTimeout(done, 800));
      return rpc(fn, body, tries + 1);
    }
    const slow = ctl && ctl.signal && ctl.signal.aborted;
    // A browser network error ("Failed to fetch", "Load failed", "offline") says
    // nothing to a member: give them a line they can read and a way to retry.
    throw new Error(slow ? "النت ضعيف — جرّب تاني." : "مفيش نت — جرّب تاني.");
  }
  if (timer) clearTimeout(timer);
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

function dropCache() { store.del(CACHE_KEY); }

let state = {
  token: "",
  data: null,
  tab: "ads",
  seg: "tasks",        // inside the ads tab: tasks | mine
  shown: FIRST_PAGE,
  mine: null,          // my listings + their pending claims
  mineError: "",
  badges: { ads: 0, balance: 0, claims: 0 },
  form: null,          // the publish form while it is open
  formError: "",
  busy: false,
  howto: false,
  boostAsk: null,      // the boost waiting for an in-page yes
  stale: false,        // the numbers on screen are the last ones we could read
  staleAt: 0,
  ledger: null,        // the member's points history, loaded on first look
  ledgerError: "",
  actives: null,       // the weekly badge + board
  activesError: "",
  topseg: "points",    // inside the TOP tab: points | active
  q: "",               // ads search
  fkind: "all",        // ads filter: type
  freward: 0,          // ads filter: minimum reward
  fleft: false,        // ads filter: only with places left
  lang: "ar",         // the bot's three: ar (as written) | en | ru
  me: null,            // «إحصائياتي»: level, tasks, referrals, ranks
  meError: "",
  boosts: null,        // the live pin/feature on each of my ads, and the prices
  boostPrices: null,
  boostBusy: false,
  ticket: false,       // the «عندي مشكلة» form is open
  ticketKind: "other",
  ticketError: "",
  ticketSent: false,
  suggest: null,       // «إعلانات مقترحة ليك»
  daily: null,         // the daily login bonus for today
  stats: null,         // the owner's per-ad numbers
  statsError: "",
};

function toast(text) {
  const said = trOne(String(text || "").trim(), langNow());
  if (said != null) text = said;
  const old = document.querySelector(".toast");
  if (old) old.remove();
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function showError(message, hint, retry, code) {
  const lang = langNow();
  const m = trOne(String(message || "").trim(), lang);
  if (m != null) message = m;
  const h = trOne(String(hint || "").trim(), lang);
  if (h != null) hint = h;
  $("tabs").hidden = true;
  $("main").innerHTML = `<div class="error"><span class="ic">⚠️</span>${esc(message)}`
    + `${hint ? `<div class="note">${esc(hint)}</div>` : ""}`
    + `${code ? `<div class="note" style="opacity:.7;font-size:11px">${esc(code)}</div>` : ""}`
    + `${retry ? '<div class="retry"><button class="open" id="again">جرّب تاني</button></div>' : ""}</div>`;
  const again = $("again");
  if (again) again.addEventListener("click", () => location.reload());
}

// A few strings live outside the DOM (a confirm box), so the DOM translator never
// reaches them. This picks the same three languages by hand.
function L(ar, en, ru) {
  return state.lang === "en" ? en : state.lang === "ru" ? ru : ar;
}

function head(me) {
  if (!me) return;
  const own = (state.me && state.me.level) || "bronze";
  $("name").innerHTML = crown(own) + esc(me.name || "عضو");
  $("name").title = me.name || "";
  $("code").textContent = me.member_code ? `عضو ${me.member_code}` : "";
  $("avatar").textContent = (me.name || "إ").trim().charAt(0);
  $("points").textContent = num(me.points);
  const lvl = $("level");
  if (lvl) {
    const level = state.me && state.me.level;
    lvl.hidden = !level;
    if (level) lvl.textContent = `${LEVEL_ICON[level] || ""} ${LEVEL_WORD[level] || ""}`.trim();
  }
  const badge = $("badge");
  const active = !!(state.actives && state.actives.badge && state.actives.badge.active);
  if (badge) badge.hidden = !active;
}

function paintBadges() {
  for (const b of $("tabs").querySelectorAll("button[data-tab]")) {
    const which = b.dataset.tab === "me" ? "balance" : b.dataset.tab === "ads" ? "ads" : null;
    const n = which ? Number(state.badges[which] || 0) : 0;
    const dot = b.querySelector(".dot");
    if (n > 0) {
      if (dot) { dot.textContent = n > 9 ? "9+" : String(n); dot.hidden = false; }
      else {
        const el = document.createElement("i");
        el.className = "dot";
        el.textContent = n > 9 ? "9+" : String(n);
        b.appendChild(el);
      }
    } else if (dot) {
      dot.remove();
    }
  }
}

function adCard(a) {
  const left = Number(a.slots_left || 0);
  const total = Number(a.slots_total || 1);
  const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((left / total) * 100))) : 0;
  const action = a.mine
    ? '<span class="mine">إعلانك — مش هتقدر تستلم مكافأته</span>'
    : a.claimed
      ? '<span class="mine">مستلم قبل كده</span>'
      : `<div class="cbtns">
           <a class="open" data-open="${esc(a.id)}" href="${esc(refHref(a.ref))}" target="_blank" rel="noopener">افتح</a>
           <a class="proof-btn" href="${esc(claimLink(a.id))}" target="_blank" rel="noopener">ابعت الإثبات</a>
           <button class="share" data-share="${esc(a.id)}" data-title="${esc(a.title)}">شارك</button>
         </div>`;
  return `
    <article class="card ad">
      <div class="t">
        <span>${esc(a.title)}</span>
        ${a.pinned ? '<span class="tag pin">📌 مثبت</span>' : a.featured ? '<span class="tag feat">⭐ مميز</span>' : ""}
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

// ---- إعلاناتي: my listings and the claims waiting on them ------------------
function claimRow(l, c) {
  return `
    <div class="claim">
      <div class="who2">
        <b dir="auto">${esc(c.claimant || "عضو")}</b>
        <small>#${esc(c.claimant_code || "")} · ${esc(when(c.at))}</small>
      </div>
      ${c.check === "member" ? `<div class="check ok">🔎 فحص تيليجرام: العضو موجود في القناة/الجروب</div>` : ""}
      ${c.check === "not_member" ? `<div class="check bad">⚠️ فحص تيليجرام: العضو مش موجود — راجع الإثبات</div>` : ""}
      ${c.proof ? `<div class="proof" dir="auto">${esc(c.proof)}</div>` : ""}
      <div class="acts">
        <button class="yes" data-claim="${esc(c.id)}" data-act="yes">موافقة</button>
        <button class="no" data-claim="${esc(c.id)}" data-act="no">رفض</button>
      </div>
    </div>`;
}

function statLine(id) {
  if (!state.stats) return "";
  const row = (state.stats.ads || []).find((a) => String(a.id) === String(id));
  if (!row) return "";
  return `<div class="stats">
    <span><b>${num(row.opens)}</b> فتحوا الإعلان</span>
    <span><b>${num(row.done)}</b> خلّصوا</span>
    <span><b>${row.rate}%</b> نسبة الإنجاز</span>
    ${row.waiting ? `<span class="wait"><b>${num(row.waiting)}</b> مستني موافقتك</span>` : ""}
  </div>`;
}

function mineSection() {
  if (state.mineError) {
    return `<div class="error" style="padding:18px"><span class="ic">⚠️</span>${esc(state.mineError)}
      <div style="margin-top:12px"><button class="yes sm" id="mine-retry">${esc(L("جرّب تاني", "Try again", "Повторить"))}</button></div></div>`;
  }
  if (!state.mine) return `<div class="sk"><i></i><i></i><i></i></div>`;
  const ads = state.mine.ads || [];
  if (!ads.length) {
    return `<div class="empty"><span class="ic">📣</span>مفيش إعلانات لسه.<br>اضغط «أضف إعلان» وابدأ من أول واحدة.</div>`;
  }
  return ads.map((l) => `
    <article class="card ad">
      <div class="t">
        <span dir="auto">${esc(l.title)}</span>
        <span class="tag">${l.status === "active" ? "شغال" : l.status === "paused" ? "موقوف" : l.status}</span>
      </div>
      <div class="slots">${num(l.reward)} نقطة · ${num(l.slots_taken)}/${num(l.slots_total)} · محجوز ${num(l.held)}</div>
      ${statLine(l.id)}
      ${boostLine(l)}
      ${(l.pending || []).length
        ? `<div class="pendhead">مستني موافقتك (${num(l.pending.length)})</div>${l.pending.map((c) => claimRow(l, c)).join("")}`
        : `<div class="note" style="margin:8px 0 0">مفيش مطالبات مستنية.</div>`}
    </article>`).join("");
}

// ---- تثبيت في TOP وإعلان مميز: النقاط بتشتري مكان أعلى ----------------
function boostLine(l) {
  if (l.status !== "active") return "";
  const prices = state.boostPrices || { pin: {}, feature: {} };
  const live = (state.boosts || {})[l.id] || {};
  const label = { pin: "تثبيت في TOP", feature: "إعلان مميز" };
  const span = { "1": "يوم", "7": "أسبوع" };
  const until = (d) => (d ? new Date(d).toLocaleDateString(state.lang === "ar" ? "ar-EG-u-nu-latn" : state.lang) : "");
  const rows = [];
  // A pin and a feature are two different things, so each has its own row: a
  // live one shows until when, the other still offers its two durations.
  for (const kind of ["pin", "feature"]) {
    const on = live[kind];
    if (on) {
      rows.push(`<div class="boost on">${kind === "pin" ? "📌" : "⭐"}
        <span>${kind === "pin" ? "مثبت لحد" : "مميز لحد"}</span> ${esc(until(on.until))}</div>`);
      continue;
    }
    const p = prices[kind] || {};
    const ask = state.boostAsk;
    if (ask && ask.id === l.id && ask.kind === kind) {
      // The confirmation lives in the page, not in a browser dialog: a dialog
      // that is dismissed by the client leaves the member with nothing at all.
      rows.push(`<div class="boost ask">
        <span>${kind === "pin" ? "📌" : "⭐"} ${esc(label[kind])} · ${esc(span[String(ask.days)])} · ${num(ask.price)} — ${esc("متأكد؟")}</span>
        <button class="yes" data-boost-yes="1">${esc("أيوه، اشتري")}</button>
        <button class="no" data-boost-no="1">${esc("لأ، خلاص")}</button>
      </div>`);
      continue;
    }
    const btns = ["1", "7"].filter((d) => p[d]).map((d) => `
      <button class="b-${kind}" data-boost="${esc(l.id)}" data-kind="${kind}" data-days="${d}">
        ${kind === "pin" ? "📌" : "⭐"} ${esc(label[kind])} · ${esc(span[d])} · ${num(p[d])}
      </button>`).join("");
    if (btns) rows.push(`<div class="boost">${btns}</div>`);
  }
  return rows.join("");
}

async function loadBoosts() {
  try {
    const out = await rpc("bot_webapp_ad_boosts", { p_token: state.token });
    if (!out || !out.ok) return;
    state.boosts = out.boosts || {};
    state.boostPrices = out.prices || null;
    if (state.tab === "ads" && state.seg === "mine") render();
  } catch (e) { /* the buttons simply do not appear */ }
}

async function buyBoost(id, kind, days) {
  if (state.boostBusy) return;
  const prices = state.boostPrices || {};
  const price = Number((prices[kind] || {})[String(days)] || 0);
  if (!price) return toast(L("السعر مش متاح دلوقتي.", "That price is not available right now.", "Цена сейчас недоступна."));
  state.boostBusy = true;
  state.boostAsk = null;
  try {
    const out = await rpc("bot_webapp_ad_boost", { p_token: state.token, p_listing: id, p_kind: kind, p_days: Number(days) });
    if (!out || !out.ok) {
      if (out && out.error === "points") return toast(L("مش كفاية رصيد.", "Not enough points.", "Недостаточно баллов."));
      if (out && out.error === "already") return toast(L("الإعلان ده عليه تثبيت شغال.", "This ad is already boosted.", "Объявление уже продвигается."));
      return toast(L("مش قادر أشتري دلوقتي.", "I cannot buy it right now.", "Не могу купить сейчас."));
    }
    if (state.data && state.data.me) state.data.me.points = out.balance;
    toast(L("تم ✅", "Done ✅", "Готово ✅"));
    loadMine();
    loadBoosts();
    // The pin changes where the ad sorts, and that ordering lives in the page's
    // own data: pull it again so the badge and the TOP strip are right away.
    if (state.token) refresh(state.token, true);
  } catch (e) {
    toast(L("مش قادر أشتري دلوقتي.", "I cannot buy it right now.", "Не могу купить сейчас."));
  } finally {
    state.boostBusy = false;
    render();
  }
}

// A boost click asks inside the page; the answer is a second, explicit tap.
function askBoost(id, kind, days) {
  const prices = state.boostPrices || {};
  const price = Number((prices[kind] || {})[String(days)] || 0);
  if (!price) return toast(L("السعر مش متاح دلوقتي.", "That price is not available right now.", "Цена сейчас недоступна."));
  state.boostAsk = { id: id, kind: kind, days: Number(days), price: price };
  render();
}

function cancelBoost() {
  state.boostAsk = null;
  render();
  toast(L("اتلغى — مفيش أي خصم.", "Cancelled — nothing was charged.", "Отменено — ничего не списано."));
}

// ---- the publish form ------------------------------------------------------
function formSection() {
  const s = (state.mine && state.mine.settings) || {};
  const fee = Number(s.publish_cost || 0);
  const minReward = Number(s.min_reward || 0);
  const minSlots = Number(s.min_slots || 1);
  const f = state.form;
  const cost = fee + Number(f.reward || 0) * Number(f.slots || 0);
  return `
    <article class="card">
      <div class="t"><span>إعلان جديد</span></div>
      <label class="f">النوع
        <select id="f-type">
          <option value="bot" ${f.type === "bot" ? "selected" : ""}>بوت</option>
          <option value="channel" ${f.type === "channel" ? "selected" : ""}>قناة</option>
          <option value="group" ${f.type === "group" ? "selected" : ""}>جروب</option>
        </select>
      </label>
      <label class="f">اسم الإعلان
        <input id="f-title" dir="auto" value="${esc(f.title || "")}" placeholder="مثال: بوت ربح مجاني">
      </label>
      <label class="f">اللينك
        <input id="f-ref" dir="ltr" value="${esc(f.ref || "")}" placeholder="https://t.me/...">
      </label>
      <label class="f">المطلوب من العضو
        <input id="f-action" dir="auto" value="${esc(f.action || "")}" placeholder="مثال: انضم للقناة وابعت سكرين شوت">
      </label>
      <div class="two">
        <label class="f">المكافأة
          <input id="f-reward" type="number" inputmode="numeric" value="${esc(f.reward || minReward)}" min="${minReward}">
        </label>
        <label class="f">عدد الأماكن
          <input id="f-slots" type="number" inputmode="numeric" value="${esc(f.slots || minSlots)}" min="${minSlots}">
        </label>
      </div>
      <div class="cost">التكلفة: <b>${num(cost)}</b> نقطة (رسوم ${num(fee)} + ${num(f.reward || 0)} × ${num(f.slots || 0)})</div>
      ${state.formError ? `<div class="error" style="padding:8px 0">${esc(state.formError)}</div>` : ""}
      <div class="acts">
        <button class="yes" id="f-send" ${state.busy ? "disabled" : ""}>${state.busy ? "…" : "انشر"}</button>
        <button class="no" id="f-cancel">إلغاء</button>
      </div>
      <div class="note">الرسوم ${num(fee)} نقطة · أقل مكافأة ${num(minReward)} · أقل عدد أماكن ${num(minSlots)} · النقاط بتتحجز على الإعلان لحد ما المهام تخلص.</div>
    </article>`;
}

// ---- بحث وفلترة في الإعلانات ----------------------------------------------
function matchesFilters(a) {
  const q = (state.q || "").trim().toLowerCase();
  if (q) {
    const hay = `${a.title || ""} ${a.task || ""} ${a.owner || ""}`.toLowerCase();
    if (!hay.includes(q)) return false;
  }
  if (state.fkind !== "all" && a.type !== state.fkind) return false;
  if (Number(state.freward || 0) > 0 && Number(a.reward || 0) < Number(state.freward)) return false;
  if (state.fleft && Number(a.slots_left || 0) <= 0) return false;
  return true;
}

function filtersBar(total, shown) {
  const kinds = [["all", "الكل"], ["channel", "قناة"], ["group", "جروب"], ["bot", "بوت"]];
  const rewards = [[0, "أي مكافأة"], [1000, "1,000+"], [5000, "5,000+"], [10000, "10,000+"]];
  const on = total !== shown ? ` · ${num(shown)}/${num(total)}` : "";
  return `
    <div class="filters">
      <input id="fq" class="fq" type="search" inputmode="search" dir="auto"
             placeholder="دوّر باسم الإعلان أو صاحبه${on}" value="${esc(state.q || "")}">
      <div class="chips">
        ${kinds.map(([k, l]) => `<button class="chip ${state.fkind === k ? "on" : ""}" data-fk="${k}">${l}</button>`).join("")}
      </div>
      <div class="chips">
        ${rewards.map(([v, l]) => `<button class="chip ${Number(state.freward) === v ? "on" : ""}" data-fr="${v}">${l}</button>`).join("")}
        <button class="chip ${state.fleft ? "on" : ""}" data-fl="1">فيه أماكن</button>
      </div>
    </div>`;
}

// ---- إعلانات مقترحة ليك ----------------------------------------------------
function suggestCard(a) {
  return `
    <article class="card ad sug">
      <div class="t"><span dir="auto">${esc(a.title)}</span></div>
      <div class="task">${esc(a.task || "")}</div>
      <div class="foot">
        <div>
          <div class="reward">${num(a.reward)} نقطة</div>
          <div class="slots">متبقي ${num(a.slots_left)}/${num(a.slots_total)}${a.owner ? " · " + esc(a.owner) : ""}</div>
        </div>
        <div class="cbtns">
          <a class="open" data-open="${esc(a.id)}" href="${esc(refHref(a.ref))}" target="_blank" rel="noopener">افتح</a>
          <a class="proof-btn" href="${esc(claimLink(a.id))}" target="_blank" rel="noopener">ابعت الإثبات</a>
        </div>
      </div>
    </article>`;
}

function suggestSection() {
  const rows = state.suggest || [];
  if (!rows.length) return "";
  return `<h2>إعلانات مقترحة ليك <span class="n">${num(rows.length)}</span></h2>
    ${rows.map(suggestCard).join("")}`;
}

function adsTab(data) {
  const ads = data.ads || [];
  const mineCount = (state.mine && state.mine.ads ? state.mine.ads : []).length;
  const seg = `
    <div class="seg">
      <button data-seg="tasks" class="${state.seg === "tasks" ? "on" : ""}">المهام</button>
      <button data-seg="mine" class="${state.seg === "mine" ? "on" : ""}">إعلاناتي${mineCount ? ` (${num(mineCount)})` : ""}</button>
    </div>`;

  if (state.seg === "mine") {
    return seg
      + `<div class="rowbtns">${state.form ? "" : '<button class="open" id="f-open">➕ أضف إعلان</button>'}</div>`
      + (state.form ? formSection() : "")
      + mineSection();
  }

  const mine = ads.filter((a) => a.mine);
  const all = ads.filter((a) => !a.mine && !a.claimed && a.slots_left > 0);
  const doable = all.filter(matchesFilters);
  const seen = ads.filter((a) => !a.mine && a.claimed);
  const first = doable.slice(0, state.shown);
  const more = doable.length - first.length;

  return seg + (state.q || state.fkind !== "all" || state.freward || state.fleft ? "" : suggestSection())
    + filtersBar(all.length, doable.length) + `
    <h2>مهام تعملها <span class="n">${doable.length ? num(doable.length) : ""}</span></h2>
    ${first.length
      ? first.map(adCard).join("")
      : `<div class="empty"><span class="ic">📭</span>${all.length
          ? "مفيش مهمة مطابقة للفلتر ده.<br>جرّب تشيل الفلتر."
          : "مفيش مهام متاحة دلوقتي.<br>أول ما حد ينشر إعلان هيظهر هنا."}</div>`}
    ${more > 0 ? `<button class="more" id="more">شوف ${num(more)} مهمة كمان</button>` : ""}
    ${seen.length ? `<h3>عملتها قبل كده</h3>${seen.slice(0, 5).map(adCard).join("")}` : ""}
    ${mine.length ? `<h3>إعلاناتك (${num(mine.length)})</h3>${mine.map(adCard).join("")}` : ""}
    <div class="note">الإعلانات بتتحدث أول ما تفتح التطبيق. النشر والاستلام من هنا أو من البوت.</div>`;
}

function howtoScreen() {
  return `
    <h2>إزاي تكسب</h2>
    <div class="card">
      <div class="step"><span class="n1">1</span><div><b>اختار مهمة</b><div class="task">من تاب الإعلانات، دوس «افتح» واعمل اللي مطلوب في المكان.</div></div></div>
      <div class="step"><span class="n1">2</span><div><b>ابعت الإثبات</b><div class="task">ارجع للبوت وابعت سكرين شوت إنك عملت المهمة.</div></div></div>
      <div class="step"><span class="n1">3</span><div><b>خد نقاطك</b><div class="task">صاحب الإعلان يوافق، والنقاط بتنزل في رصيدك على طول.</div></div></div>
    </div>
    <div class="card">
      <div class="task">وعايز أكتر؟ اعزم أصحابك بلينك الإحالة: كل صاحب يكمّل أول مهمة = 1,000 نقطة ليك ويدخل في ترتيب المسابقة.</div>
      <div class="acts"><button class="yes" id="howto-go">روح للينك الإحالة</button></div>
    </div>
    <div class="acts"><button class="no" id="howto-back">🔙 رجوع</button></div>
    <div class="note">النقاط بتتشترى وتتصرف على الإعلانات والترقيات. التطبيق للعرض والمتابعة والنشر بس.</div>`;
}

function dailySection() {
  const d = state.daily;
  if (!d) return `<div class="sk"><i></i></div>`;
  if (d.taken) {
    return `<div class="card"><div class="t"><span>🎁 مكافأة النهاردة اتاخدت</span>
      <span class="tag">${num(d.amount)} نقطة</span></div>
      <div class="task">ترجع تاخدها تاني بعد نص الليل بتوقيت القاهرة.</div></div>`;
  }
  return `<div class="card"><div class="t"><span>🎁 مكافأة الدخول النهاردة</span>
      <span class="tag">${num(d.amount)} نقطة</span></div>
    <div class="task">نفس مكافأة البوت بالظبط — بتتاخد مرة واحدة في اليوم، من هنا أو من البوت.</div>
    <div class="acts"><button class="yes" id="take-daily">خد الـ${num(d.amount)} نقطة</button></div></div>`;
}

// The bot's own words for every kind of movement, so the history reads the same
// in all three languages. The database sends its Arabic label; this is the same
// label in the language the member picked.
const LEDGER_WORDS = {
  reward: "مكافأة مهمة",
  reward_out: "مكافأة إعلان دائم",
  hold: "حجز مكافأة إعلان",
  fee: "رسوم نشر إعلان",
  refund: "استرجاع حجز",
  clawback: "خصم مغادرة",
  clawback_return: "رجوع خصم",
  grant: "منحة",
  stars: "شراء نقاط بالنجوم",
  referral: "مكافأة إحالة",
  starter: "رصيد البداية",
  daily: "مكافأة الدخول اليومي",
  contest: "جائزة المسابقة الأسبوعية",
  merge: "دمج حساب",
};

function ledgerLabel(row) {
  const word = LEDGER_WORDS[row.kind];
  const said = word ? trOne(word, langNow()) : null;
  if (said != null) return said;
  return row.label || row.reason || "";
}

function ledgerRow(r) {
  const up = Number(r.delta) >= 0;
  return `
    <div class="led">
      <div class="ledl">
        <b dir="auto">${esc(ledgerLabel(r))}</b>
        <small>${esc(when(r.at))}</small>
      </div>
      <div class="ledv ${up ? "up" : "down"}">${up ? "+" : "−"}${num(Math.abs(Number(r.delta) || 0))}</div>
    </div>`;
}

function ledgerSection() {
  if (state.ledger === null) return `<div class="sk"><i></i><i></i><i></i></div>`;
  if (state.ledgerError) return `<div class="note">${esc(state.ledgerError)}</div>`;
  if (!state.ledger.length) return `<div class="empty"><span class="ic">🧾</span>مفيش حركة على رصيدك لسه.</div>`;
  return `<div class="card">${state.ledger.map(ledgerRow).join("")}</div>`;
}

// «إحصائياتي» — the member's own numbers, from one call. Nothing here is
// invented: every figure is what the bot already counted.
const LEVEL_WORD = { bronze: "برونزي", silver: "فضي", gold: "ذهبي" };
const LEVEL_ICON = { bronze: "🥉", silver: "🥈", gold: "🥇" };

// «فضي» and «ذهبي» wear a crown next to their name on TOP. Bronze gets nothing:
// the crown is what the level buys, so it has to mean something.
function crown(level) {
  if (level !== "silver" && level !== "gold") return "";
  return `<span class="crown" title="${esc(LEVEL_WORD[level] || "")}">👑</span> `;
}

function statsSection() {
  const me = state.me;
  if (me === null) return `<div class="sk"><i></i><i></i><i></i></div>`;
  if (state.meError) {
    return `<div class="card"><div class="note">${esc(state.meError)}</div>
      <div class="acts"><button class="yes" id="me-retry">جرّب تاني</button></div></div>`;
  }
  const level = me.level || "bronze";
  const word = LEVEL_WORD[level] || LEVEL_WORD.bronze;
  const icon = LEVEL_ICON[level] || LEVEL_ICON.bronze;
  // The bar runs between this level's floor and the next level's floor, so it
  // shows what this level still needs, not the whole ladder again.
  const floors = { bronze: 0, silver: 10, gold: 50 };
  const from = floors[level] != null ? floors[level] : 0;
  const to = me.next_level_at;
  const pct = to && to > from
    ? Math.max(0, Math.min(100, Math.round(((me.tasks - from) / (to - from)) * 100)))
    : 100;
  const xp = to
    ? `<div class="xp"><i style="width:${pct}%"></i></div>
       <div class="xp-meta"><span>${num(me.tasks)} / ${num(to)}</span><span>مهمة</span></div>`
    : `<div class="xp"><i style="width:100%"></i></div>
       <div class="xp-meta"><span>${num(me.tasks)}</span><span>مهمة</span></div>`;
  const next = to
    ? `<div class="note"><span>فاضل</span> <b>${num(me.to_next)}</b> <span>مهمة على المستوى اللي بعده.</span></div>`
    : `<div class="note">وصلت أعلى مستوى.</div>`;
  return `
    <div class="card">
      <div class="lvl">
        <div class="medal">${icon}</div>
        <div class="lw"><b>${word}</b><small>مستواك:</small></div>
        <span class="tag">${num(me.tasks)} مهمة</span>
      </div>
      ${xp}
      ${next}
    </div>
    <div class="grid2">
      <div class="stat"><div class="ic">📋</div><b>${num(me.tasks)}</b><span>مهامك</span></div>
      <div class="stat"><div class="ic">📊</div><b>${num(me.tasks_week)}</b><span>آخر ٧ أيام</span></div>
      <div class="stat"><div class="ic">💰</div><b>${num(me.points_from_tasks)}</b><span>نقاط من المهام</span></div>
      <div class="stat"><div class="ic">🤝</div><b>${num(me.referrals_confirmed)}</b><span>إحالاتك المؤكدة</span></div>
    </div>
    <div class="card">
      <div class="row"><span class="nm">إحالاتك المعلقة</span><span class="val">${num(me.referrals_pending)}</span></div>
      <div class="row"><span class="nm">ترتيبك في TOP</span><span class="val">${num(me.rank_top)}</span></div>
      <div class="row"><span class="nm">ترتيبك في النشطين</span><span class="val">${num(me.rank_actives)}</span></div>
    </div>
    <div class="card">
      <div class="acts"><button class="yes" id="card-make">🎴 <span>كارت إنجازي</span></button></div>
      <div class="note">صورة فيها ملخص إنجازك من أرقامك الحقيقية، جاهزة للمشاركة.</div>
      <div id="card-here"></div>
    </div>`;
}

// ---- «كارت إنجازي»: the member's own numbers as one picture --------------
// Drawn on the phone, from the numbers the app already has, so nothing new is
// asked of the database and no name or balance leaves the device until the
// member himself sends the picture. No promise of money anywhere on it.
const CARD_W = 1080;
const CARD_H = 1350;

// A word in the member's language, or the Arabic when the table has none.
function word(text) {
  return trOne(text, langNow()) || text;
}

function cardFont(px, weight) {
  return `${weight || 700} ${px}px system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif`;
}

function roundRect(g, x, y, w, h, r) {
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r);
  g.arcTo(x, y, x + w, y, r);
  g.closePath();
}

function achievementCanvas() {
  const me = state.me;
  if (!me || !me.ok) return null;
  const c = document.createElement("canvas");
  c.width = CARD_W;
  c.height = CARD_H;
  const g = c.getContext("2d");
  if (!g) return null;
  const rtl = langNow() !== "en" && langNow() !== "ru";
  const x = rtl ? CARD_W - 84 : 84;
  const align = rtl ? "right" : "left";

  // the surface
  const bg = g.createLinearGradient(0, 0, CARD_W, CARD_H);
  bg.addColorStop(0, "#070b15");
  bg.addColorStop(0.55, "#0b1224");
  bg.addColorStop(1, "#101a33");
  g.fillStyle = bg;
  g.fillRect(0, 0, CARD_W, CARD_H);
  const glow = g.createRadialGradient(CARD_W / 2, 220, 40, CARD_W / 2, 220, 620);
  glow.addColorStop(0, "rgba(124,156,255,0.32)");
  glow.addColorStop(1, "rgba(124,156,255,0)");
  g.fillStyle = glow;
  g.fillRect(0, 0, CARD_W, 780);
  g.direction = rtl ? "rtl" : "ltr";
  g.textAlign = align;
  g.textBaseline = "alphabetic";

  // brand
  g.fillStyle = "#a3bcff";
  g.font = cardFont(40, 800);
  g.fillText(word("إحالاتي"), x, 132);
  g.fillStyle = "#6b7a99";
  g.font = cardFont(28, 500);
  g.fillText(word("المهام والنقاط"), x, 182);

  // the level, opposite the brand
  const level = me.level || "bronze";
  const pill = `${LEVEL_ICON[level] || LEVEL_ICON.bronze} ${word(LEVEL_WORD[level] || LEVEL_WORD.bronze)}`;
  g.font = cardFont(32, 700);
  const pw = g.measureText(pill).width + 60;
  const px = rtl ? 84 : CARD_W - 84 - pw;
  g.fillStyle = "rgba(255,209,102,0.12)";
  roundRect(g, px, 92, pw, 72, 36);
  g.fill();
  g.strokeStyle = "rgba(255,209,102,0.45)";
  g.lineWidth = 2;
  roundRect(g, px, 92, pw, 72, 36);
  g.stroke();
  g.fillStyle = "#ffd166";
  g.textAlign = "center";
  g.fillText(pill, px + pw / 2, 140);
  g.textAlign = align;

  // the headline number: what they actually finished
  const week = Number(me.tasks_week || 0);
  const total = Number(me.tasks || 0);
  const big = week > 0 ? week : total;
  const caption = week > 0 ? word("مهمة خلصتها في آخر ٧ أيام") : word("مهمة خلصتها");
  g.fillStyle = "#f3f6fb";
  g.font = cardFont(190, 800);
  g.fillText(num(big), x, 470);
  g.fillStyle = "#8e9bb3";
  g.font = cardFont(40, 600);
  g.fillText(caption, x, 545);

  // the four numbers, in two rows of two
  const stats = [
    ["📋", num(total), word("مهامك")],
    ["💰", num(me.points_from_tasks), word("نقاط من المهام")],
    ["🤝", num(me.referrals_confirmed), word("إحالاتك المؤكدة")],
    ["🏆", num(me.rank_top), word("ترتيبك في TOP")],
  ];
  const bw = (CARD_W - 168 - 32) / 2;
  const bh = 200;
  for (let i = 0; i < stats.length; i += 1) {
    const col = i % 2;
    const row = Math.floor(i / 2);
    const bx = rtl ? CARD_W - 84 - bw - col * (bw + 32) : 84 + col * (bw + 32);
    const by = 660 + row * (bh + 32);
    g.fillStyle = "rgba(255,255,255,0.05)";
    roundRect(g, bx, by, bw, bh, 28);
    g.fill();
    g.strokeStyle = "rgba(255,255,255,0.09)";
    g.lineWidth = 2;
    roundRect(g, bx, by, bw, bh, 28);
    g.stroke();
    g.textAlign = "center";
    g.fillStyle = "#8e9bb3";
    g.font = cardFont(34, 600);
    g.fillText(stats[i][0], bx + bw / 2, by + 62);
    g.fillStyle = "#f3f6fb";
    g.font = cardFont(62, 800);
    g.fillText(stats[i][1], bx + bw / 2, by + 132);
    g.fillStyle = "#8e9bb3";
    g.font = cardFont(26, 500);
    g.fillText(stats[i][2], bx + bw / 2, by + 174);
    g.textAlign = align;
  }

  // footer: where it came from, and who it belongs to
  g.fillStyle = "#6b7a99";
  g.font = cardFont(28, 500);
  g.fillText("easy-cash-exchange.surge.sh", x, CARD_H - 96);
  const code = state.data && state.data.me && state.data.me.member_code;
  if (code) {
    g.textAlign = rtl ? "left" : "right";
    g.fillText(`${word("عضو")} ${code}`, rtl ? 84 : CARD_W - 84, CARD_H - 96);
    g.textAlign = align;
  }
  g.fillStyle = "rgba(255,255,255,0.10)";
  g.fillRect(84, CARD_H - 150, CARD_W - 168, 2);
  return c;
}

function cardBlob(canvas) {
  return new Promise((done) => {
    if (canvas.toBlob) canvas.toBlob((b) => done(b), "image/png");
    else done(null);
  });
}

async function showCard() {
  const box = $("card-here");
  const canvas = achievementCanvas();
  if (!canvas) {
    toast("مش قادر أجهّز الكارت دلوقتي. جرّب تاني.");
    return;
  }
  const blob = await cardBlob(canvas);
  if (!blob) {
    toast("مش قادر أجهّز الكارت دلوقتي. جرّب تاني.");
    return;
  }
  const url = URL.createObjectURL(blob);
  if (box) {
    box.innerHTML = `<img class="cardart" src="${url}" alt="${esc(word("كارت إنجازي"))}">
      <div class="acts">
        <button class="yes" id="card-share">شارك الكارت</button>
        <button class="no" id="card-save">نزّل الصورة</button>
      </div>`;
    translateDom(box);
    const share = $("card-share");
    if (share) share.addEventListener("click", () => sendCard(blob, url));
    const save = $("card-save");
    if (save) save.addEventListener("click", () => saveCard(url));
  }
  haptic("impactOccurred");
}

async function sendCard(blob, url) {
  const file = typeof File === "function" ? new File([blob], "ehalaty-achievement.png", { type: "image/png" }) : null;
  if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch (e) { /* the member closed the sheet, or the client refused: save it */ }
  }
  saveCard(url);
}

function saveCard(url) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "ehalaty-achievement.png";
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast("اتحفظ الكارت في جهازك.");
}

function ticketSection() {
  if (state.ticketSent) {
    return `<div class="card"><div class="task">اتبعتت ✅ هنرد عليك في البوت.</div></div>`;
  }
  if (!state.ticket) {
    return `<div class="card"><div class="acts"><button class="yes" id="ticket-open">عندي مشكلة</button></div></div>`;
  }
  const kinds = [["ad", "إعلان"], ["points", "نقاط"], ["proof", "إثبات"],
                 ["app", "التطبيق"], ["other", "حاجة تانية"]];
  return `
    <div class="card">
      <div class="t"><span>عندي مشكلة</span></div>
      <div class="chips">${kinds.map(([k, label]) =>
        `<button class="chip ${state.ticketKind === k ? "on" : ""}" data-tk="${k}">${label}</button>`).join("")}</div>
      <textarea id="ticket-text" rows="4" placeholder="اكتب مشكلتك هنا">${esc(state.ticketText || "")}</textarea>
      ${state.ticketError ? `<div class="note">${esc(state.ticketError)}</div>` : ""}
      <div class="acts">
        <button class="yes" id="ticket-send">ابعت للمالك</button>
        <button class="no" id="ticket-cancel">إلغاء</button>
      </div>
    </div>`;
}

function meTab(data) {
  const me = data.me || {};
  const link = `${BOT_URL}?startapp=${encodeURIComponent(me.invite_code || "")}`;
  return `
    <h2>رصيدي</h2>
    <div class="card">
      <div class="hero">
        <div class="big">${num(me.points)}<small>نقطة</small></div>
        <div class="coin">🪙</div>
      </div>
      <div class="task" style="margin-top:10px">النقاط بتتحوّل لك لما صاحب الإعلان يوافق على إثباتك.</div>
      <div class="acts"><button class="yes" id="howto-open">إزاي تكسب؟</button></div>
    </div>
    <h2>إحصائياتي</h2>
    ${statsSection()}
    <h2>مكافأة الدخول</h2>
    ${dailySection()}
    <h2>سجل النقاط</h2>
    ${ledgerSection()}
    <h2>لينك الإحالة</h2>
    <div class="card">
      <div class="task" style="direction:ltr;text-align:left;word-break:break-all;-webkit-line-clamp:2">${esc(link)}</div>
      <div class="foot">
        <span class="slots">كل صاحب يسجّل ويعمل أول مهمة = نقطة في ترتيبك</span>
        <a class="open" href="${esc(link)}" target="_blank" rel="noopener">شارك</a>
      </div>
      <div class="note">اللينك بيفتح التطبيق على طول لصاحبك، والنقطة بتتحسب لما يكمّل أول مهمة.</div>
    </div>
    <h2>عندي مشكلة؟</h2>
    ${ticketSection()}
    <div class="note">شراء النقاط بالنجوم من جوه البوت.</div>`;
}

function activeBoard() {
  if (state.actives === null) return `<div class="sk"><i></i><i></i><i></i></div>`;
  if (state.activesError) return `<div class="note">${esc(state.activesError)}</div>`;
  const badge = (state.actives && state.actives.badge) || { active: false, tasks: 0, points: 0 };
  const rows = (state.actives && state.actives.board) || [];
  const mine = `
    <div class="card">
      <div class="t"><span>${badge.active ? "🏅 عضو نشط" : "لسه مش نشط"}</span>
        <span class="tag">آخر ٧ أيام</span></div>
      <div class="task">${badge.active
        ? `خلّصت ${num(badge.tasks)} مهمة وكسبت ${num(badge.points)} نقطة من المهام.`
        : "أول مهمة تخلّصها في آخر ٧ أيام بتخليك عضو نشط وتدخل ترتيب النشطين."}</div>
    </div>`;
  const board = rows.length
    ? `<div class="card">${rows.map((r) => `
        <div class="row ${r.mine ? "me" : ""} ${r.place === 1 ? "top1" : ""}">
          <span class="place">${r.place}</span>
          <span class="nm" dir="auto">${esc(r.name || "عضو")} <small>#${esc(r.member_code || "")} · ${num(r.tasks)} مهمة</small></span>
          <span class="val">${num(r.points)}</span>
        </div>`).join("")}</div>`
    : `<div class="empty"><span class="ic">🏅</span>مفيش نشاط مسجّل في آخر ٧ أيام لسه.</div>`;
  return `<h2>نشطين الأسبوع <span class="n">من المهام بس</span></h2>${mine}${board}
    <div class="note">الترتيب ده بالنقاط اللي جت من المهام في آخر ٧ أيام. مكافآت الإحالات والمنح مش داخلة فيه.</div>`;
}

function topTab(data) {
  const seg = `
    <div class="seg">
      <button data-top="points" class="${state.topseg === "points" ? "on" : ""}">أعلى الأعضاء</button>
      <button data-top="active" class="${state.topseg === "active" ? "on" : ""}">نشطين الأسبوع</button>
    </div>`;
  if (state.topseg === "active") return seg + activeBoard();
  const rows = data.top || [];
  const pinned = (data.ads || []).filter((a) => a.pinned);
  const strip = pinned.length
    ? `<div class="strip"><div class="striphead">📌 إعلانات مثبتة</div>${pinned.map((a) => `
        <a class="stripcard" href="${esc(refHref(a.ref))}" target="_blank" rel="noopener">
          <b dir="auto">${esc(a.title)}</b><small>${num(a.reward)} · ${esc(a.owner || "")}</small>
        </a>`).join("")}</div>`
    : "";
  if (!rows.length) return seg + `<div class="empty"><span class="ic">🏆</span>الترتيب فاضي لسه.</div>`;
  return seg + strip + `<h2>أعلى الأعضاء</h2><div class="card">${rows.map((r) => `
    <div class="row ${r.mine ? "me" : ""} ${r.place === 1 ? "top1" : ""}">
      <span class="place">${r.place}</span>
      <span class="nm" dir="auto">${crown(r.level)}${esc(r.name || "عضو")} <small>#${esc(r.member_code || "")}</small></span>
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
      : `<div class="empty"><span class="ic">🎯</span>مفيش حد دخل الترتيب لسه.<br>اعزم أصحابك — أول مهمة لكل واحد بتعدّ لك.</div>`}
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
  const body = state.howto ? howtoScreen() : TABS[state.tab](data);
  const stale = state.stale
    ? `<div class="stale"><span>⚠️ ${esc(L("مش قادر أحدّث الأرقام — دي آخر نسخة.", "Cannot refresh — these are the last numbers.", "Не могу обновить — это последние данные."))}</span>
         <button class="yes sm" id="stale-retry">${esc(L("جرّب تاني", "Try again", "Повторить"))}</button></div>`
    : "";
  $("main").innerHTML = stale + body;
  $("tabs").hidden = false;
  for (const b of $("tabs").querySelectorAll("button")) {
    b.classList.toggle("on", b.dataset.tab === state.tab && !state.howto);
  }
  paintBadges();
  wire();
  if (state.tab === "me" && !state.howto) {
    if (state.ledger === null) loadLedger();
    if (state.daily === null) loadDaily();
    if (state.me === null) loadMe();
  }
  if (state.tab === "ads" && state.seg === "mine" && state.stats === null) loadStats();
  if (state.tab === "ads" && state.seg === "mine" && state.boosts === null) loadBoosts();
  translateDom(document.body);
  window.scrollTo({ top: 0 });
}

// One delegated listener set, re-bound after every render.
function wire() {
  const more = $("more");
  if (more) more.addEventListener("click", () => { state.shown += FIRST_PAGE * 2; render(); });

  for (const b of document.querySelectorAll(".seg button")) {
    b.addEventListener("click", () => {
      state.seg = b.dataset.seg;
      state.formError = "";
      if (state.seg === "mine" && !state.mine) loadMine();
      render();
    });
  }

  const open = $("f-open");
  if (open) open.addEventListener("click", () => {
    const s = (state.mine && state.mine.settings) || {};
    state.form = { type: "bot", title: "", ref: "", action: "",
                   reward: Number(s.min_reward || 0), slots: Number(s.min_slots || 1) };
    state.formError = "";
    render();
  });
  const cancel = $("f-cancel");
  if (cancel) cancel.addEventListener("click", () => { state.form = null; state.formError = ""; render(); });
  const send = $("f-send");
  if (send) send.addEventListener("click", submitForm);
  for (const id of ["f-type", "f-title", "f-ref", "f-action", "f-reward", "f-slots"]) {
    const el = $(id);
    if (el) el.addEventListener("input", () => {
      state.form.type = $("f-type").value;
      state.form.title = $("f-title").value;
      state.form.ref = $("f-ref").value;
      state.form.action = $("f-action").value;
      state.form.reward = Number($("f-reward").value || 0);
      state.form.slots = Number($("f-slots").value || 0);
    });
  }

  for (const b of document.querySelectorAll("button[data-claim]")) {
    b.addEventListener("click", () => decide(b.dataset.claim, b.dataset.act === "yes"));
  }
  for (const b of document.querySelectorAll("button[data-boost]")) {
    b.addEventListener("click", () => askBoost(b.dataset.boost, b.dataset.kind, b.dataset.days));
  }
  const boostYes = document.querySelector("button[data-boost-yes]");
  if (boostYes) boostYes.addEventListener("click", () => {
    const ask = state.boostAsk;
    if (ask) buyBoost(ask.id, ask.kind, ask.days);
  });
  const boostNo = document.querySelector("button[data-boost-no]");
  if (boostNo) boostNo.addEventListener("click", cancelBoost);
  const howtoBack = $("howto-back");
  if (howtoBack) howtoBack.addEventListener("click", () => { state.howto = false; state.tab = "me"; render(); });
  const mineRetry = $("mine-retry");
  if (mineRetry) mineRetry.addEventListener("click", () => {
    state.mineError = "";
    render();
    loadMine();
    loadBoosts();
  });
  const staleRetry = $("stale-retry");
  if (staleRetry) staleRetry.addEventListener("click", () => {
    if (!state.token) return location.reload();
    toast(L("بجرّب تاني…", "Trying again…", "Пробую снова…"));
    refresh(state.token, false).then(() => { state.stale = false; render(); })
      .catch(() => { state.stale = true; render(); toast(L("لسه مفيش نت.", "Still offline.", "Всё ещё нет сети.")); });
  });

  const fq = $("fq");
  if (fq) {
    fq.addEventListener("input", () => {
      state.q = fq.value;
      state.shown = FIRST_PAGE;
      render();
      const again = $("fq");
      if (again) {
        again.focus();
        const end = again.value.length;
        try { again.setSelectionRange(end, end); } catch (e) { /* search inputs vary */ }
      }
    });
  }
  for (const b of document.querySelectorAll("button[data-fk]")) {
    b.addEventListener("click", () => { state.fkind = b.dataset.fk; state.shown = FIRST_PAGE; render(); });
  }
  for (const b of document.querySelectorAll("button[data-fr]")) {
    b.addEventListener("click", () => { state.freward = Number(b.dataset.fr || 0); state.shown = FIRST_PAGE; render(); });
  }
  const fl = document.querySelector("button[data-fl]");
  if (fl) fl.addEventListener("click", () => { state.fleft = !state.fleft; state.shown = FIRST_PAGE; render(); });
  for (const b of document.querySelectorAll("button[data-share]")) {
    b.addEventListener("click", () => shareAd(b.dataset.share, b.dataset.title));
  }
  for (const b of document.querySelectorAll("button[data-top]")) {
    b.addEventListener("click", () => {
      state.topseg = b.dataset.top;
      if (state.topseg === "active" && state.actives === null) loadActives();
      else render();
    });
  }

  for (const a of document.querySelectorAll("[data-open]")) {
    a.addEventListener("click", () => trackOpen(a.dataset.open));
  }
  const takeBtn = $("take-daily");
  if (takeBtn) takeBtn.addEventListener("click", takeDaily);

  const meRetry = $("me-retry");
  if (meRetry) meRetry.addEventListener("click", () => { state.me = null; loadMe(); });
  const cardMake = $("card-make");
  if (cardMake) cardMake.addEventListener("click", showCard);
  const tOpen = $("ticket-open");
  if (tOpen) tOpen.addEventListener("click", () => {
    state.ticket = true; state.ticketError = ""; render();
  });
  const tCancel = $("ticket-cancel");
  if (tCancel) tCancel.addEventListener("click", () => {
    state.ticket = false; state.ticketError = ""; render();
  });
  const tSend = $("ticket-send");
  if (tSend) tSend.addEventListener("click", submitTicket);
  for (const chip of $("main").querySelectorAll("[data-tk]")) {
    chip.addEventListener("click", () => {
      const box = $("ticket-text");
      if (box) state.ticketText = box.value;
      state.ticketKind = chip.dataset.tk;
      render();
    });
  }

  const howtoOpen = $("howto-open");
  if (howtoOpen) howtoOpen.addEventListener("click", () => { state.howto = true; render(); });
  const howtoGo = $("howto-go");
  if (howtoGo) howtoGo.addEventListener("click", () => { state.howto = false; state.tab = "me"; render(); });
}

async function loadSuggest() {
  if (!state.token || state.suggest !== null) return;
  try {
    const out = await rpc("bot_webapp_suggest", { p_token: state.token, p_limit: 3 });
    state.suggest = (out && out.ok && out.ads) || [];
  } catch (err) { state.suggest = []; }
  if (state.tab === "ads") render();
}

async function submitTicket() {
  const box = $("ticket-text");
  const text = String((box ? box.value : state.ticketText) || "").trim();
  state.ticketText = text;
  if (text.length < 5) {
    state.ticketError = "اكتب 5 حروف على الأقل.";
    render();
    return;
  }
  try {
    const out = await rpc("bot_webapp_ticket",
      { p_token: state.token, p_kind: state.ticketKind, p_body: text });
    if (out && out.ok) {
      state.ticketSent = true;
      state.ticket = false;
      state.ticketText = "";
      state.ticketError = "";
      render();
      return;
    }
    state.ticketError = (out && out.error === "too_many")
      ? "عندك 3 تذاكر مفتوحة — استنى الرد."
      : "مش قادر أبعت دلوقتي.";
  } catch (err) {
    state.ticketError = "مش قادر أبعت دلوقتي.";
  }
  render();
}

// One light row per open: who, when, which language. It goes out after the screen
// is already drawn and nothing waits for it, so a slow network never delays a page.
let openLogged = false;
function logOpen() {
  if (openLogged || !state.token) return;
  openLogged = true;
  rpc("bot_webapp_open_log", { p_token: state.token, p_lang: state.lang }).catch(() => {});
}

async function loadMe() {
  if (!state.token || state.me !== null) return;
  try {
    const out = await rpc("bot_webapp_me", { p_token: state.token });
    if (out && out.ok) { state.me = out; state.meError = ""; head(state.data && state.data.me); }
    else { state.me = {}; state.meError = "مش قادر أجيب أرقامك دلوقتي."; }
  } catch (err) {
    state.me = {};
    state.meError = "مش قادر أجيب أرقامك دلوقتي.";
  }
  if (state.tab === "me") render();
}

async function loadDaily() {
  if (!state.token) return;
  try {
    const out = await rpc("bot_webapp_daily", { p_token: state.token });
    state.daily = out && out.ok ? { amount: out.amount, taken: out.taken } : { amount: 0, taken: true };
  } catch (err) { state.daily = { amount: 0, taken: true }; }
  if (state.tab === "me") render();
}

async function takeDaily() {
  if (state.busy || !state.token) return;
  state.busy = true;
  try {
    const out = await rpc("bot_webapp_take_daily", { p_token: state.token });
    if (out && out.ok && out.paid) {
      state.daily = { amount: out.amount, taken: true };
      if (state.data && state.data.me) state.data.me.points = out.points;
      haptic("notificationOccurred");
      toast(`اتضاف ${num(out.amount)} نقطة لرصيدك 🎁`);
    } else {
      state.daily = { amount: (state.daily || {}).amount || 0, taken: true };
      toast("مكافأة النهاردة اتاخدت خلاص");
    }
  } catch (err) {
    toast("مش قادر أستلم المكافأة دلوقتي");
  }
  state.busy = false;
  state.ledger = null;
  render();
}

async function loadStats() {
  if (!state.token || state.stats !== null) return;
  try {
    const out = await rpc("bot_webapp_ad_stats", { p_token: state.token });
    state.stats = out && out.ok ? out : { ads: [] };
    state.statsError = "";
  } catch (err) {
    state.stats = { ads: [] };
    state.statsError = "مش قادر أجيب إحصائيات إعلاناتك دلوقتي.";
  }
  if (state.tab === "ads" && state.seg === "mine") render();
}

function trackOpen(id) {
  if (!state.token || !id) return;
  rpc("bot_webapp_ad_open", { p_token: state.token, p_listing: id }).catch(() => {});
}

async function loadLedger() {
  if (!state.token) return;
  try {
    const out = await rpc("bot_webapp_ledger", { p_token: state.token, p_limit: 40 });
    if (out && out.ok) {
      state.ledger = out.rows || [];
      state.ledgerError = "";
    } else {
      state.ledger = [];
      state.ledgerError = "مش قادر أجيب سجل النقاط دلوقتي.";
    }
  } catch (err) {
    state.ledger = [];
    state.ledgerError = "مش قادر أجيب سجل النقاط دلوقتي.";
  }
  render();
}

async function loadActives() {
  if (!state.token) return;
  try {
    const out = await rpc("bot_webapp_actives", { p_token: state.token });
    if (out && out.ok) {
      state.actives = out;
      state.activesError = "";
    } else {
      state.actives = { badge: { active: false, tasks: 0, points: 0 }, board: [] };
      state.activesError = "مش قادر أجيب ترتيب النشطين دلوقتي.";
    }
  } catch (err) {
    state.actives = { badge: { active: false, tasks: 0, points: 0 }, board: [] };
    state.activesError = "مش قادر أجيب ترتيب النشطين دلوقتي.";
  }
  render();
}

function shareAd(id, title) {
  const url = shareLink(id, title);
  haptic("light");
  if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
  else window.open(url, "_blank", "noopener");
}

async function submitForm() {
  if (state.busy || !state.form) return;
  const f = state.form;
  state.busy = true;
  state.formError = "";
  render();
  try {
    const out = await rpc("bot_webapp_create_ad", {
      p_token: state.token,
      p_type: f.type,
      p_title: f.title,
      p_ref: f.ref,
      p_action: f.action,
      p_reward: Number(f.reward || 0),
      p_slots: Number(f.slots || 1),
    });
    if (!out || !out.ok) {
      state.formError = (out && out.message) || "مش قادر أنشر الإعلان.";
    } else {
      state.form = null;
      haptic("notificationOccurred");
      toast("الإعلان اتنشر ✅");
      await refresh(state.token, true);
      await loadMine();
    }
  } catch (err) {
    state.formError = String(err && err.message ? err.message : err);
  }
  state.busy = false;
  render();
}

async function decide(claimId, approve) {
  if (state.busy) return;
  state.busy = true;
  try {
    const out = await rpc("bot_webapp_decide_claim", {
      p_token: state.token, p_claim: claimId, p_approve: !!approve,
    });
    if (!out || !out.ok) {
      toast((out && out.message) || "مش قادر أنفّذ الطلب.");
    } else {
      haptic(approve ? "notificationOccurred" : "impactOccurred");
      toast(approve ? "تمت الموافقة ✅" : "تم الرفض");
      await loadMine();
      await refresh(state.token, true);
    }
  } catch (err) {
    toast(String(err && err.message ? err.message : err));
  }
  state.busy = false;
  render();
}

async function loadMine() {
  state.mineError = "";
  try {
    const out = await rpc("bot_webapp_my_ads", { p_token: state.token });
    if (!out || !out.ok) {
      state.mineError = (out && out.message) || "مش قادر أقرأ إعلاناتك.";
      state.mine = { ads: [], settings: {} };
    } else {
      state.mine = out;
    }
  } catch (err) {
    state.mineError = String(err && err.message ? err.message : err);
    state.mine = { ads: [], settings: {} };
  }
  render();
}

// Opening a tab is what clears its dot.
async function markSeen(what) {
  if (!state.token) return;
  try { await rpc("bot_webapp_seen", { p_token: state.token, p_what: what }); } catch (e) { /* ignore */ }
}

$("tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-tab]");
  if (!btn) return;
  const tab = btn.dataset.tab;
  if (tab === state.tab && !state.howto) return;
  state.tab = tab;
  state.howto = false;
  haptic("selectionChanged");
  if (tab === "ads") {
    state.badges.ads = 0;
    if (state.seg === "mine" && !state.mine) loadMine();
    markSeen("ads");
  }
  if (tab === "me") { state.badges.balance = 0; markSeen("balance"); }
  render();
});

async function refresh(token, quiet) {
  try {
    const data = await rpc("bot_webapp_data", { p_token: token });
    if (!data || !data.ok) throw new Error((data && data.error) || "session");
    state.token = token;
    state.data = data;
    state.stale = false;
    writeCache(data);
    if (data.badges) state.badges = data.badges;
    render();
    logOpen();
    if (state.suggest === null) loadSuggest();
    return true;
  } catch (err) {
    // The numbers on screen are the last ones we could read: say so, and give
    // the member a way to try again, instead of pretending they are current.
    state.stale = true;
    state.staleAt = Date.now();
    render();
    if (!quiet) throw err;
    return false;
  }
}

async function boot() {
  state.lang = store.get(LANG_KEY) || "ar";
  await loadI18n();
  applyLang(state.lang);
  const langRow = $("langs");
  if (langRow) {
    langRow.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-lang]");
      if (!b) return;
      if (b.dataset.lang === state.lang) return;
      applyLang(b.dataset.lang);
      render();
      // A text node that was translated cannot be translated back, so the one
      // honest switch is a fresh boot in the picked language. The cached
      // screen makes it instant.
      setTimeout(() => location.reload(), 60);
    });
  }
  const cached = readCache();
  const saved = store.get(TOKEN_KEY) || "";
  if (cached) {
    state.data = cached;
    if (cached.badges) state.badges = cached.badges;
    render();
  }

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
    if (data.badges) state.badges = data.badges;
    writeCache(data);
    render();
    logOpen();
    loadMe();
  } catch (err) {
    if (state.data) return toast("مش قادر أحدّث الأرقام دلوقتي — دي آخر نسخة.");
    dropCache();
    showError("حصلت مشكلة وأنا بفتح التطبيق.",
      String(err && err.message ? err.message : err), true);
  }
}

boot();
