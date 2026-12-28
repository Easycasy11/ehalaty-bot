// إحالاتي — Telegram Mini App.
//
// Identity comes from Telegram's initData and is checked in the database
// (public.bot_webapp_auth), which is the only place holding the derived signing
// key. The page never trusts initDataUnsafe, and the session token it gets back
// is what the later reads use.
const SUPABASE_URL = "https://stblxvucvidmbdmqhcnj.supabase.co";
const SUPABASE_KEY = "sb_publishable_42Em3hb5EXIFT3wBV0begw_uD121G6R";
const BOT_URL = "https://t.me/EhalatyaiBot";
const TOKEN_KEY = "ehalaty_app_token";

const tg = (window.Telegram && window.Telegram.WebApp) || null;
if (tg) {
  try { tg.ready(); tg.expand(); } catch (e) { /* older clients */ }
  try { if (tg.setHeaderColor) tg.setHeaderColor("secondary_bg_color"); } catch (e) { /* ignore */ }
}

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => Number(n || 0).toLocaleString("en-US");
const refHref = (ref) => {
  const v = String(ref || "").trim();
  if (!v) return BOT_URL;
  return /^https?:\/\//i.test(v) ? v : "https://t.me/" + v.replace(/^@/, "");
};
const refShort = (ref) => String(ref || "").replace(/^https?:\/\/(t\.me|telegram\.me)\//i, "").replace(/^@/, "");

let state = { token: "", data: null, tab: "ads" };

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

function showError(message, hint) {
  $("loading").remove();
  $("tabs").hidden = true;
  $("main").innerHTML = `<div class="error">${esc(message)}${hint ? `<div class="note">${esc(hint)}</div>` : ""}</div>`;
}

function head(me) {
  if (!me) return;
  $("name").textContent = me.name || "عضو";
  $("code").textContent = me.member_code ? `عضو ${me.member_code}` : "";
  $("avatar").textContent = (me.name || "إ").trim().charAt(0);
  $("points").textContent = num(me.points);
}

function adsTab(data) {
  const ads = data.ads || [];
  const mine = ads.filter((a) => a.mine);
  const doable = ads.filter((a) => !a.mine && !a.claimed && a.slots_left > 0);
  const seen = ads.filter((a) => !a.mine && a.claimed);

  const card = (a) => `
    <article class="card">
      <div class="t">${esc(a.title)}${a.mine ? '<span class="tag">إعلانك</span>' : ""}</div>
      <div class="task">${esc(a.task || "")}</div>
      <div class="foot">
        <div>
          <div class="reward">${num(a.reward)} نقطة</div>
          <div class="slots">متبقي ${num(a.slots_left)}/${num(a.slots_total)}${a.owner ? " · " + esc(a.owner) : ""}</div>
        </div>
        ${a.mine
          ? '<span class="mine">مش هتقدر تستلم مكافأته</span>'
          : a.claimed
            ? '<span class="mine">مستلم قبل كده</span>'
            : `<a class="open" href="${esc(refHref(a.ref))}" target="_blank" rel="noopener">افتح</a>`}
      </div>
    </article>`;

  const block = (title, rows, empty) => `
    <h2>${title}</h2>
    ${rows.length ? rows.map(card).join("") : `<div class="empty">${empty}</div>`}`;

  return `
    ${block("مهام تعملها", doable, "مفيش مهام متاحة دلوقتي من أعضاء تانيين. أول ما حد ينشر إعلان هيظهر هنا.")}
    ${seen.length ? `<h3>عملتها قبل كده</h3>${seen.slice(0, 5).map(card).join("")}` : ""}
    ${mine.length ? `<h3>إعلاناتك</h3>${mine.map(card).join("")}` : ""}
    <div class="note">الإعلانات بتتحدث أول ما تفتح التطبيق من جديد. الشراء والاستلام من جوه البوت.</div>`;
}

function meTab(data) {
  const me = data.me || {};
  const link = `${BOT_URL}?start=${encodeURIComponent(me.invite_code || "")}`;
  return `
    <h2>رصيدي</h2>
    <div class="card">
      <div class="t">${num(me.points)} نقطة</div>
      <div class="task">النقاط بتتحوّل لك لما صاحب الإعلان يوافق على إثباتك.</div>
    </div>
    <h2>لينك الإحالة</h2>
    <div class="card">
      <div class="task" style="direction:ltr;text-align:left;word-break:break-all">${esc(link)}</div>
      <div class="foot">
        <span class="slots">كل صاحب يسجّل ويعمل أول مهمة = نقطة في ترتيبك</span>
        <a class="open" href="${esc(link)}" target="_blank" rel="noopener">شارك</a>
      </div>
    </div>
    <div class="note">نشر إعلان جديد، واستلام الإثباتات، وشراء النقاط — كلها من جوه البوت.</div>`;
}

function topTab(data) {
  const rows = data.top || [];
  if (!rows.length) return `<div class="empty">الترتيب فاضي لسه.</div>`;
  return `<h2>أعلى الأعضاء</h2><div class="card">${rows.map((r) => `
    <div class="row ${r.mine ? "me" : ""}">
      <span class="place">${r.place}</span>
      <span class="nm">${esc(r.name || "عضو")} <small style="color:var(--muted)">#${esc(r.member_code || "")}</small></span>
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
      <div class="task">الدعوة بتتحسب لما صاحبها يكمّل أول مهمة. باقي ${esc(left)}.</div>
    </div>
    ${rows.length ? `<div class="card">${rows.map((r) => `
      <div class="row ${r.mine ? "me" : ""}">
        <span class="place">${r.place}</span>
        <span class="nm">${esc(r.name || "عضو")} <small style="color:var(--muted)">#${esc(r.member_code || "")}</small></span>
        <span class="val">${num(r.invites)}</span>
      </div>`).join("")}</div>`
      : `<div class="empty">مفيش حد دخل الترتيب لسه.</div>`}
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

function render() {
  const data = state.data;
  head(data.me);
  const body = {
    ads: adsTab, me: meTab, top: topTab, contest: contestTab, buy: buyTab,
  }[state.tab](data);
  $("main").innerHTML = body;
  const loading = $("loading");
  if (loading) loading.remove();
  $("tabs").hidden = false;
  for (const b of $("tabs").querySelectorAll("button")) {
    b.classList.toggle("on", b.dataset.tab === state.tab);
  }
}

$("tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-tab]");
  if (!btn || btn.dataset.tab === state.tab) return;
  state.tab = btn.dataset.tab;
  if (tg && tg.HapticFeedback) { try { tg.HapticFeedback.selectionChanged(); } catch (err) { /* ignore */ } }
  render();
});

async function boot() {
  const saved = localStorage.getItem(TOKEN_KEY) || "";
  try {
    if (saved) {
      const data = await rpc("bot_webapp_data", { p_token: saved });
      if (data && data.ok) {
        state.token = saved;
        state.data = data;
        return render();
      }
      localStorage.removeItem(TOKEN_KEY);
    }
    const idata = initData();
    if (!idata) {
      return showError("افتح التطبيق من جوه تيليجرام.", "من البوت: اضغط زر «التطبيق».");
    }
    const auth = await rpc("bot_webapp_auth", { p_init_data: idata });
    if (!auth || !auth.ok) {
      return showError("مش قادر أتحقق من حسابك.", (auth && auth.message) || "");
    }
    state.token = auth.token;
    localStorage.setItem(TOKEN_KEY, auth.token);
    const data = await rpc("bot_webapp_data", { p_token: state.token });
    if (!data || !data.ok) {
      return showError("الجلسة انتهت.", "اقفل التطبيق وافتحه تاني من البوت.");
    }
    state.data = data;
    render();
  } catch (err) {
    showError("حصلت مشكلة وأنا بفتح التطبيق.", String(err && err.message ? err.message : err));
  }
}

boot();
