/* the Supabase client is served from this site (supabase.js), not a third-party CDN,
   so a slow or blocked CDN can never leave the app dead on a phone */
const createClient = (window.supabase && window.supabase.createClient) || null;
if (!createClient) {
  const box = document.getElementById("auth-msg");
  if (box) { box.className = "msg err"; box.textContent = "مش قادرين نحمّل التطبيق. اقفل الصفحة وافتحها تاني."; }
  throw new Error("supabase client bundle missing");
}

const SUPABASE_URL = "https://stblxvucvidmbdmqhcnj.supabase.co";
const SUPABASE_KEY = "sb_publishable_42Em3hb5EXIFT3wBV0begw_uD121G6R";

const sb = createClient(SUPABASE_URL, SUPABASE_KEY, {
  auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true }
});

/* ---------------- strings ---------------- */
const STR = {
  ar: {
    brandSub: "تبادل الإحالات",
    signOut: "خروج", signIn: "دخول", signUp: "حساب جديد",
    authTitle: "ادخل على إحالاتي",
    authSub: "تبادل إحالات على تلجرام: تنشر إعلان قناتك، وتعمل مهام الأعضاء التانيين، وتاخد نقاط.",
    howTitleShort: "إزاي بيشتغل؟",
    step1Title: "سجّل بالإيميل", step1: "ثانية واحدة، من غير تأكيد إيميل.",
    step2Title: "انشر إعلانك", step2: "قناتك أو جروبك أو بوتك، وحدد المكافأة.",
    step3Title: "اجمع نقاط", step3: "اعمل مهام الأعضاء التانيين، والنقاط بتنزل في رصيدك لما يتأكدوا.",
    starterHint: "كل حساب جديد بيبدأ بنقاط ترحيبية تكفي أول إعلان.",
    copyInvite: "انسخ لينك الدعوة", openChannel: "افتح القناة", openGroup: "افتح الجروب", openBot: "افتح البوت",
    goMine: "روح لإعلانك", fillFields: "كمّل البيانات الأول: اسم الإعلان، اللينك، والمهمة المطلوبة.",
    errListingLimit: "وصلت للحد الأقصى: {n} إعلانات نشطة في نفس الوقت. وقّف إعلان أو امسحه، وبعدها ضيف الجديد.",
    listingCapNote: "الحد الأقصى {n} إعلانات نشطة في نفس الوقت. كل إعلان بيدفع رسومه ويحجز مكافأته لوحده.",
    browseEmptyHasListing: "وصلت للحد الأقصى من الإعلانات النشطة. تقدر توقّف إعلان أو تمسحه من «إعلاني» وتضيف غيره.",
    email: "الإيميل", password: "كلمة السر", displayName: "اسمك اللي هيظهر",
    confirmSent: "بعتنا لينك تأكيد على إيميلك. افتحه واضغط اللينك وهترجع هنا مسجّل دخول. لو مش لاقيه بص في الـ Spam.",
    resendConfirm: "ابعت لينك التأكيد تاني", resendSent: "بعتناه تاني، بص على إيميلك.",
    confirming: "بنتأكد من حسابك…", confirmFailed: "لينك التأكيد مش صالح أو انتهت صلاحيته. جرّب تسجّل دخول، أو اطلب لينك جديد.",
    confirmedWelcome: "اتأكد إيميلك، أهلاً بيك في إحالاتي.",
    errCredentials: "الإيميل أو كلمة السر غلط.",
    errEmailTaken: "الإيميل ده مسجّل قبل كده، جرّب تدخل بيه.",
    errWeakPassword: "كلمة السر قصيرة، خليها 6 حروف على الأقل.",
    errEmailNotConfirmed: "لازم تأكد إيميلك الأول من اللينك اللي بعتناه.",
    errRateLimit: "محاولات كتير في وقت قصير، استنى شوية وجرّب تاني.",
    errPermission: "مش مسموح لك تعمل الخطوة دي.",
    errBanned: "حسابك موقوف، كلّم مسؤول الموقع.",
    errNetwork: "في مشكلة في الاتصال، جرّب تاني.",
    errGeneric: "حصلت مشكلة، جرّب تاني.",
    errNoPoints: "نقاطك مش كفاية. النشر بيكلف نقاط، والمكافأة بتتحجز من رصيدك. اعمل مهام عند أعضاء تانيين الأول.",
    errRewardNotHeld: "مكافأة الإعلان مش محجوزة، مش هنقدر نصرفها.",
    errOneListing: "عندك إعلان بالفعل. إعلان واحد بس لكل حساب.",
    errAlreadyPaid: "الإعلان ده اتصرف فيه بالفعل.",
    errPendingClaim: "عندك طلب مستني على الإعلان ده — راجعه الأول من «مراجعة»، وبعدها تقدر تحذف أو توقف.",
    errUnexpected: "حصل خطأ غير متوقع. جرّب تاني، ولو المشكلة كملت ابعت صورة الشاشة دي.",
    errTitleShort: "اسم الإعلان قصير، اكتبه كامل.",
    errRefShort: "اللينك أو اليوزر قصير، اكتبه كامل.",
    errActionShort: "اكتب المطلوب من العضو.",
    listingUpdated: "اتعدّل الإعلان.",
    editRewardNote: "المكافأة الحالية {n} نقطة، ومش بتتعدل من هنا.",
    shareSite: "شارك الموقع", shareInvite: "شارك لينك الدعوة", shareCopied: "اللينك اتنسخ، ابعته لأي حد.",
    yourListing: "إعلانك", errSelfClaim: "ده إعلانك انت، مش هتقدر تعمل مهمته.",
    tabPromo: "طلبات الترويج", promoLink: "لأصحاب القنوات: انشر عننا وخد نقاط",
    pkLink: "باقات ترويج مدفوعة — وصّل قناتك لمشتركين",
    pkTitle: "باقات ترويج", pkSub: "بنعرض قناتك على أعضاء إحالاتي بالمشتركين اللي تختارهم. الدفع يدوي، والتأكيد من الإدارة.",
    pkMembers: "{n} مشترك", pkPrice: "${n}", pkOrder: "اطلب الباقة", pkSelected: "الباقة المختارة",
    pkChannelName: "اسم القناة", pkChannelLink: "لينك القناة", pkContact: "وسيلة تواصل (اختياري)",
    pkContactPh: "يوزر تلجرام أو إيميل", pkSend: "ابعت الطلب", pkSent: "وصل طلبك، وهنراجعه ونبعتلك تعليمات الدفع.",
    pkMine: "طلبات الباقات", pkNone: "مفيش طلبات لسه.",
    pkPending: "مستني المراجعة", pkApproved: "مقبول — مستني الدفع", pkPaid: "مدفوع ومؤكد", pkRejected: "مرفوض",
    pkPayNote: "تعليمات الدفع", pkNeedAccount: "محتاج حساب على إحالاتي عشان نتابع طلبك. سجّل دخول الأول.",
    pkPayNetwork: "الشبكة", pkPayWallet: "عنوان المحفظة", pkCopy: "نسخ", pkCopied: "اتنسخ",
    pkPayWarn: "ابعت USDT على شبكة {net} بس — أي شبكة تانية الفلوس بتضيع.",
    pkBack: "رجوع للموقع", pkErrPackage: "اختار باقة الأول.",
    pkAdminTitle: "طلبات الباقات المدفوعة", pkAdminEmpty: "مفيش طلبات باقات.",
    pkApprove: "موافقة", pkReject: "رفض", pkMarkPaid: "تأكيد الدفع", pkApprovedMsg: "اتقبل الطلب، والعميل هيتنبه.",
    pkRejectedMsg: "اترفض الطلب.", pkPaidMsg: "اتأكد الدفع.",
    promoTitle: "لأصحاب القنوات: انشر عن إحالاتي وخد نقاط",
    promoSub: "عندك قناة على تلجرام؟ انشر بوست عن إحالاتي، ابعت لينكه، وبعد المراجعة بنحول لك نقاط تقدر تنشر بيها إعلانك في الموقع.",
    promoStep1: "انشر بوست عن إحالاتي في قناتك.",
    promoStep2: "ابعت اسم القناة ولينك البوست.",
    promoStep3: "بعد المراجعة، النقاط بتنزل في رصيدك.",
    promoRewardLine: "مكافأة كل بوست مقبول بتبدأ من {n} نقطة وتزيد لو التفاعل قوي.",
    promoFormTitle: "ابعت طلبك", promoChannel: "اسم القناة", promoChannelLink: "لينك القناة",
    promoPostLink: "لينك البوست اللي نشرته", promoNote: "ملاحظة (اختياري)",
    promoNotePh: "أي حاجة تحب تقولها للمراجعة", promoSubmit: "ابعت الطلب",
    promoNeedAccount: "الطلب محتاج حساب على إحالاتي عشان النقاط توصل لك. سجّل دخول أو اعمل حساب من الصفحة الرئيسية الأول.",
    promoMine: "طلباتك", promoNone: "مفيش طلبات لسه.", promoBack: "رجوع للموقع",
    pkUpdatesTitle: "🔔 عندك {n} تحديث على طلبات الباقات",
    pkUpdatesSub: "دي آخر قرارات طلباتك — التفاصيل تحت في «طلباتك».",
    pkUpdatesAria: "تحديثات طلبات الباقات",
    promoSent: "وصل الطلب، وهنراجعه ونحول النقاط.",
    promoAdminTitle: "طلبات الترويج", promoAdminSub: "وافق أو ارفض، والموافقة بتحوّل النقاط على طول.",
    promoAdminEmpty: "مفيش طلبات مستنية.", promoRejectTitle: "رفض الطلب",
    promoRejectReason: "سبب الرفض (هيظهر للعضو)", promoApproved: "اتقبل الطلب والنقاط اتحولت.",
    promoRejected: "الطلب اترفض.", promoReason: "سبب الرفض",
    errPromoDupChannel: "انت بعت طلب لنفس القناة قبل كده.", errPromoDupPost: "البوست ده اتبعت قبل كده.",
    promoApproveTitle: "قبول الطلب", promoAmount: "النقاط اللي هتتحول", promoAmountHint: "المقترح {n} نقطة. غيّرها حسب تفاعل البوست.",
    promoApprovedWith: "اتقبل الطلب واتحولت {n} نقطة.", promoRewardCol: "المكافأة", promoBadAmount: "اكتب رقم نقاط صحيح.",
    promoFloorWarn: "ده أقل من {n} نقطة، واللي مكتوب في الصفحة إن المكافأة بتبدأ من {n}. لو صرفت أقل، العضو هيحس إن الوعد اتغير.",
    searchPh: "دوّر على إعلان…", filterType: "النوع", filterAll: "الكل",
    sortLabel: "الترتيب", sortNew: "الأحدث", sortHigh: "الأعلى نقاط", sortLow: "الأقل نقاط",
    noResults: "مفيش إعلان مطابق.", noResultsHint: "جرّب كلمة تانية أو شيل الفلتر.",
    clearFilters: "شيل الفلتر", installApp: "ضيف الموقع على شاشتك", installDone: "اتضاف، هتلاقيه على الشاشة.",
    costNote: "النشر بيكلف {cost} نقطة، والمكافأة بتتحجز من رصيدك. رصيدك: {bal} نقطة.",
    pinnedTag: "مثبت",
    statsConfirmed: "اتأكدوا", statsPending: "مستنيين مراجعة",
    statsTitle: "أرقام الموقع",
    statTotalUsers: "حسابات مسجلة", statUsersToday: "حسابات النهاردة",
    statVisitsTotal: "زيارات الموقع", statVisitsToday: "زيارات النهاردة",
    statReferred: "دخلوا بلينك دعوة",
    statMyRefTotal: "إجمالي إحالاتك", statMyRefToday: "إحالات النهاردة", statMyRefPoints: "نقاط من الإحالات",
    refCapNote: "حد الدعوات: {cap} دعوة في اليوم لكل حساب، والعدّاد بيرجع من أول كل يوم بتوقيت القاهرة.",
    statsNote: "الأرقام دي من قاعدة البيانات على طول. الزيارات بتتحسب من أول ما اتفعل العدّاد، مش من أول يوم للموقع.",
    statsHint: "الأرقام على كل إعلان بتعد اللي عملوا المهمة واتأكدوا على المنصة، مش مشتركين قناتك في تلجرام.",
    inviteTitle: "لينك الدعوة", inviteSub: "كل واحد يسجّل من لينكك تاخد {bonus} نقطة، من غير حد أقصى لعدد الدعوات.",
    inviteCopy: "انسخ اللينك", inviteCopied: "اتنسخ.", inviteCopyManual: "اضغط على اللينك وانسخه يدوي.",
    inviteStats: "دخلوا بلينك {n} · نقاط من الدعوات {pts}",
    invitedByFriend: "انت داخل بدعوة من صديق ({code}) على إحالاتي. سجّل وحسابك بيبدأ بنقاطك الترحيبية.",
    browseEmptyHint: "الموقع لسه في أوله. انشر إعلانك انت الأول، وابعت لينك الدعوة لأصحابك، وأول ما يدخل أعضاء هيبقى فيه مهام تعملها وتاخد عليها نقاط.",
    mineEmptyHint: "ضيف إعلانك، وحدد المكافأة، وهتتحجز من رصيدك.",
    claimsEmptyHint: "افتح استكشف، نفّذ مهمة، وابعت الإثبات.",
    reviewEmptyHint: "لما حد يبعت إثبات على إعلانك هيظهر هنا.", grantTitle: "زوّد نقاط", grant: "زوّد", grantDone: "اتزودت النقاط.", grantPh: "عدد النقاط",
    errNotAdmin: "الحاجة دي للأدمن بس.",
    starterNote: "كل حساب جديد بيبدأ بـ {starter} نقطة، تكفي إعلان واحد. بعد كده النقاط بتيجي من مهام بتعملها عند أعضاء تانيين.",
    tabBrowse: "استكشف", tabMine: "إعلاني", tabClaims: "مطالباتي", tabReview: "مراجعة", tabAdmin: "الأدمن", tabProfile: "حسابي",
    browseTitle: "إعلانات الأعضاء", browseSub: "نفّذ الإجراء، وبعدها ابعت الإثبات.",
    browseEmpty: "مفيش إعلانات من أعضاء تانيين لسه",
    claimBtn: "أرسلت الإثبات", claimTitle: "ابعت الإثبات",
    proofText: "الإثبات", proofTextPh: "اكتب إيه اللي عملته، أو حسابك عند صاحب الإعلان",
    proofShot: "سكرين شوت (اختياري)", proofShotHint: "صورة واحدة، أقصى حجم 5 ميجا",
    send: "ابعت", cancel: "إلغاء", close: "قفل",
    claimSent: "وصل الطلب ✅ هيتراجع خلال ٢٤ ساعة، ولو مفيش مراجعة بيتوافق تلقائي.",
    autoNote: "⏰ صاحب الإعلان عنده ٢٤ ساعة يراجع، وبعدها بيتوافق تلقائي.",
    alreadyClaimed: "انت بعت إثبات للإعلان ده قبل كده.",
    mineTitle: "إعلاني", mineSub: "إعلاناتك، وكل واحدة بتعدّ مكافأتها لوحدها.",
    mineNone: "مفيش إعلان ليك لحد الآن.", addListing: "ضيف إعلان", editListing: "تعديل",
    permTag: "دائم", permNote: "الإعلان ده دائم: مش بيتوقف ومش بيتشال، وبيظهر دايمًا مثبت في أول القايمة.",
    deleteListing: "حذف", pauseListing: "إيقاف مؤقت", resumeListing: "تشغيل", deleteConfirm: "متأكد إنك عايز تحذف الإعلان؟ ده مش هيرجع.",
    fieldType: "النوع", typeChannel: "قناة", typeGroup: "جروب", typeBot: "بوت",
    fieldTitle: "اسم الإعلان", fieldRef: "اليوزر أو لينك الدعوة", fieldRefHint: "مثال: @mychannel أو https://t.me/+abc",
    fieldAction: "المطلوب من العضو", fieldActionHint: "مثال: انضم واقعد أسبوع",
    fieldReward: "النقاط", rewardHint: "أقصى حاجة 100000 نقطة.",
    fieldSlots: "عدد الأشخاص المطلوب", slotsHint: "من 1 لـ 1600. الإجمالي = العدد × المكافأة + رسوم النشر.",
    slotsLeft: "متبقي {left} من {total}", errListingFull: "الإعلان ده خلص، عدد الأشخاص المطلوب اتكمل.",
    save: "حفظ", saved: "اتحفظ.",
    statusActive: "نشط", statusPaused: "موقوف", statusCompleted: "خلص",
    claimsCount: "المطالبات", listingSaved: "اتحفظ الإعلان.",
    claimsTitle: "مطالباتي", claimsSub: "كل اللي بعتله إثبات وحالته.",
    claimsEmpty: "لسه مابعتش أي إثبات.", pointsEarned: "النقاط",
    reviewTitle: "مراجعة المطالبات", reviewSub: "المطالبات على إعلاناتك.",
    reviewEmpty: "مفيش مطالبات مستنية.", approve: "تأكيد", reject: "رفض",
    approved: "اتأكدت المطالبة، والنقاط اتحولت مرة واحدة.", rejected: "اترفضت المطالبة.",
    adminTitle: "لوحة الأدمن", adminSub: "كل المطالبات المستنية وكل الحسابات.",
    adminEmpty: "مفيش حاجة مستنية.", usersTitle: "الحسابات", ban: "إيقاف", unban: "تشغيل",
    leftReportLabel: "بلاغ مغادرة", leftReportPoints: "اتخصم {n} نقطة", leftReportAuto: "تلقائي من البوت",
    leftReportOwner: "صاحب الإعلان", leftReportsCount: "بلاغات «غادر»",
    errRewardMin: "أقل مكافأة مسموحة للمهمة {n} نقطة.",
    bannedTag: "موقوف", banDone: "اتغيرت حالة الحساب.",
    profileTitle: "حسابي", profileSub: "بياناتك ونقاطك.",
    points: "نقاطك", howTitle: "النقاط بتشتغل إزاي؟",
    howBody: "لما صاحب إعلان يأكد إثباتك، النقاط بتنزل في رصيدك مرة واحدة من المبلغ المحجوز. صاحب الإعلان عنده ٢٤ ساعة يراجع، ولو ماراجعش بيتوافق تلقائيًا وتاخد النقاط برضه.",
    telegramLabel: "يوزر تلجرام (اختياري)", saveProfile: "حفظ البيانات", profileSaved: "اتحفظت بياناتك.",
    loading: "لحظة…", anonNote: "انت مش داخل. سجّل دخول عشان تشوف الإعلانات.",
    rewardUnit: "نقطة", by: "صاحب الإعلان", proofLabel: "الإثبات:",
    refresh: "تحديث", forbidden: "مش مسموح."
  },
  en: {
    brandSub: "Referral exchange",
    signOut: "Sign out", signIn: "Sign in", signUp: "Create account",
    authTitle: "Sign in to Ehalaty",
    authSub: "A referral exchange for Telegram: publish your channel's listing, do other members' tasks, and earn points.",
    howTitleShort: "How it works",
    step1Title: "Sign up with your email", step1: "Takes a second, no email confirmation.",
    step2Title: "Publish your listing", step2: "Your channel, group or bot, and the reward you set.",
    step3Title: "Earn points", step3: "Do other members' tasks; the points land in your balance when they confirm.",
    starterHint: "Every new account starts with welcome points, enough for your first listing.",
    copyInvite: "Copy invite link", openChannel: "Open channel", openGroup: "Open group", openBot: "Open bot",
    goMine: "Go to my listing", fillFields: "Fill in the listing name, the link and the task first.",
    errListingLimit: "You have reached the limit: {n} active listings at a time. Pause or delete one, then add the new one.",
    listingCapNote: "Up to {n} active listings at a time. Each listing pays its own fee and holds its own reward.",
    browseEmptyHasListing: "You already have a listing. Edit it from \"My listing\", and do other members\u2019 tasks from here.",
    email: "Email", password: "Password", displayName: "Display name",
    confirmSent: "We sent a confirmation link to your email. Open it and tap the link and you land back here signed in. Check spam if you cannot find it.",
    resendConfirm: "Send the link again", resendSent: "Sent again, check your email.",
    confirming: "Confirming your account…", confirmFailed: "That confirmation link is not valid or has expired. Try signing in, or ask for a new link.",
    confirmedWelcome: "Your email is confirmed, welcome to Ehalaty.",
    errCredentials: "Wrong email or password.",
    errEmailTaken: "That email already has an account. Try signing in.",
    errWeakPassword: "Password is too short, use at least 6 characters.",
    errEmailNotConfirmed: "Confirm your email first using the link we sent.",
    errRateLimit: "Too many attempts. Wait a moment and try again.",
    errPermission: "You are not allowed to do that.",
    errBanned: "Your account is suspended. Contact the site admin.",
    errNetwork: "Connection problem, try again.",
    errGeneric: "Something went wrong, try again.",
    errNoPoints: "Not enough points. Publishing costs points and the reward is held from your balance. Do other members' tasks first.",
    errRewardNotHeld: "This listing's reward is not held, so it cannot be paid out.",
    errOneListing: "You already have a listing. One listing per account.",
    errAlreadyPaid: "This listing has already paid out.",
    errPendingClaim: "You have a request waiting on this listing — review it first in «Review», then you can delete or pause it.",
    errUnexpected: "Something unexpected went wrong. Try again, and send a screenshot of this if it keeps happening.",
    errTitleShort: "The listing name is too short.",
    errRefShort: "The link or username is too short.",
    errActionShort: "Write what the member must do.",
    listingUpdated: "Listing updated.",
    editRewardNote: "Current reward: {n} points. The reward cannot be changed here.",
    shareSite: "Share the site", shareInvite: "Share my invite link", shareCopied: "Link copied, send it to anyone.",
    yourListing: "Your listing", errSelfClaim: "This is your own listing, you cannot claim it.",
    tabPromo: "Promotion requests", promoLink: "For channel owners: post about us, earn points",
    pkLink: "Paid promotion packages — put your channel in front of members",
    pkTitle: "Promotion packages", pkSub: "We show your channel to Ehalaty members, in the package you pick. Payment is manual and confirmed by the admin.",
    pkMembers: "{n} members", pkPrice: "${n}", pkOrder: "Order this package", pkSelected: "Selected package",
    pkChannelName: "Channel name", pkChannelLink: "Channel link", pkContact: "Contact (optional)",
    pkContactPh: "Telegram username or email", pkSend: "Send the order", pkSent: "We got your order. We will review it and send you the payment steps.",
    pkMine: "Package orders", pkNone: "No orders yet.",
    pkPending: "Waiting for review", pkApproved: "Approved — payment pending", pkPaid: "Paid and confirmed", pkRejected: "Rejected",
    pkPayNote: "Payment instructions", pkNeedAccount: "You need an Ehalaty account so we can follow your order. Sign in first.",
    pkPayNetwork: "Network", pkPayWallet: "Wallet address", pkCopy: "Copy", pkCopied: "Copied",
    pkPayWarn: "Send USDT on the {net} network only — on any other network the funds are lost.",
    pkBack: "Back to the site", pkErrPackage: "Pick a package first.",
    pkAdminTitle: "Paid package orders", pkAdminEmpty: "No package orders.",
    pkApprove: "Approve", pkReject: "Reject", pkMarkPaid: "Confirm payment", pkApprovedMsg: "Order approved, the customer will be notified.",
    pkRejectedMsg: "Order rejected.", pkPaidMsg: "Payment confirmed.",
    promoTitle: "For channel owners: post about Ehalaty, earn points",
    promoSub: "Run a Telegram channel? Publish a post about Ehalaty, send us its link, and after review we credit points you can spend on your own listing.",
    promoStep1: "Publish a post about Ehalaty in your channel.",
    promoStep2: "Send the channel name and the post link.",
    promoStep3: "After review, the points land in your account.",
    promoRewardLine: "Every approved post starts at {n} points and goes up when the engagement is strong.",
    promoFormTitle: "Send your request", promoChannel: "Channel name", promoChannelLink: "Channel link",
    promoPostLink: "Link to the post you published", promoNote: "Note (optional)",
    promoNotePh: "Anything the reviewer should know", promoSubmit: "Send request",
    promoNeedAccount: "A request needs an Ehalaty account so the points have somewhere to land. Sign in or create an account from the main page first.",
    promoMine: "Your requests", promoNone: "No requests yet.", promoBack: "Back to the site",
    pkUpdatesTitle: "🔔 You have {n} package update(s)",
    pkUpdatesSub: "These are the latest decisions on your orders — details are below in «Your orders».",
    pkUpdatesAria: "Package order updates",
    promoSent: "Request received, we will review it and credit the points.",
    promoAdminTitle: "Promotion requests", promoAdminSub: "Approve or reject. Approving pays the points immediately.",
    promoAdminEmpty: "No pending requests.", promoRejectTitle: "Reject request",
    promoRejectReason: "Reason (the member will see it)", promoApproved: "Approved and points paid.",
    promoRejected: "Request rejected.", promoReason: "Reason",
    errPromoDupChannel: "You already sent a request for this channel.", errPromoDupPost: "This post was already submitted.",
    promoApproveTitle: "Approve request", promoAmount: "Points to pay", promoAmountHint: "Suggested {n} points. Change it to match how the post performed.",
    promoApprovedWith: "Approved, {n} points paid.", promoRewardCol: "Reward", promoBadAmount: "Enter a valid number of points.",
    promoFloorWarn: "That is below the {n} points the page promises as a starting reward. Paying less makes the offer look changed.",
    searchPh: "Search listings…", filterType: "Type", filterAll: "All",
    sortLabel: "Sort", sortNew: "Newest", sortHigh: "Most points", sortLow: "Fewest points",
    noResults: "No listing matches.", noResultsHint: "Try another word or clear the filter.",
    clearFilters: "Clear filters", installApp: "Add to home screen", installDone: "Added. Look for it on your home screen.",
    errNotAdmin: "Admins only.",
    costNote: "Publishing costs {cost} points and the reward is held from your balance. Your balance: {bal} points.",
    starterNote: "Every new account starts with {starter} points, enough for one listing. After that you earn by doing other members' tasks.",
    pinnedTag: "Pinned",
    statsConfirmed: "Confirmed", statsPending: "In review",
    statsTitle: "Site numbers",
    statTotalUsers: "Registered accounts", statUsersToday: "Accounts today",
    statVisitsTotal: "Site visits", statVisitsToday: "Visits today",
    statReferred: "Arrived on an invite",
    statMyRefTotal: "Your referrals, total", statMyRefToday: "Referrals today", statMyRefPoints: "Points from referrals",
    refCapNote: "Invite limit: {cap} rewarded invites per account per day, and the counter resets at midnight Cairo time.",
    statsNote: "These come straight from the database. Visits are counted from when the counter was switched on, not from day one.",
    statsHint: "These numbers count people who did the task and were confirmed on the platform, not your Telegram channel subscribers.",
    inviteTitle: "Your invite link", inviteSub: "Every person who signs up from your link earns you {bonus} points, with no limit on how many invites.",
    inviteCopy: "Copy link", inviteCopied: "Copied.", inviteCopyManual: "Select the link and copy it.",
    inviteStats: "Joined with your link: {n} · points from invites: {pts}",
    invitedByFriend: "You arrived on a friend's invite ({code}). Sign up and your account starts with your welcome points.",
    grantTitle: "Add points", grant: "Add", grantDone: "Points added.", grantPh: "Points",
    browseEmptyHint: "The site is just starting. Publish your own listing first and share your invite link; once members join there will be tasks to do for points.",
    mineEmptyHint: "Add your listing, set the reward, and it is held from your balance.",
    claimsEmptyHint: "Open Browse, do a task, and send your proof.",
    reviewEmptyHint: "When someone sends proof on your listing it shows up here.",
    tabBrowse: "Browse", tabMine: "My listing", tabClaims: "My claims", tabReview: "Review", tabAdmin: "Admin", tabProfile: "Profile",
    browseTitle: "Member listings", browseSub: "Do the action, then send proof.",
    browseEmpty: "No listings from other members yet",
    claimBtn: "I sent proof", claimTitle: "Send proof",
    proofText: "Proof", proofTextPh: "What you did, or your handle with the owner",
    proofShot: "Screenshot (optional)", proofShotHint: "One image, up to 5 MB",
    send: "Send", cancel: "Cancel", close: "Close",
    claimSent: "Sent ✅ It will be reviewed within 24 hours; if the owner does not review it, it is approved automatically.",
    autoNote: "⏰ The listing owner has 24 hours to review; after that it is approved automatically.",
    alreadyClaimed: "You already sent proof for this listing.",
    mineTitle: "My listings", mineSub: "Your listings; each one holds its own reward.",
    mineNone: "You have no listing yet.", addListing: "Add listing", editListing: "Edit",
    permTag: "Permanent", permNote: "This listing is permanent: it cannot be paused or deleted, and it always shows pinned at the top of the list.",
    deleteListing: "Delete", pauseListing: "Pause", resumeListing: "Resume", deleteConfirm: "Delete this listing? This cannot be undone.",
    fieldType: "Type", typeChannel: "Channel", typeGroup: "Group", typeBot: "Bot",
    fieldTitle: "Listing title", fieldRef: "Username or invite link", fieldRefHint: "e.g. @mychannel or https://t.me/+abc",
    fieldAction: "What the member must do", fieldActionHint: "e.g. join and stay a week",
    fieldReward: "Points", rewardHint: "Up to 100000 points.",
    fieldSlots: "People needed", slotsHint: "1 to 1600. Total = people x reward + publish fee.",
    slotsLeft: "{left} of {total} left", errListingFull: "This listing is full.",
    save: "Save", saved: "Saved.",
    statusActive: "Active", statusPaused: "Paused", statusCompleted: "Completed",
    claimsCount: "Claims", listingSaved: "Listing saved.",
    claimsTitle: "My claims", claimsSub: "Everything you sent proof for, and its status.",
    claimsEmpty: "You have not sent any proof yet.", pointsEarned: "Points",
    reviewTitle: "Review claims", reviewSub: "Claims on your listings.",
    reviewEmpty: "No claims waiting.", approve: "Confirm", reject: "Reject",
    approved: "Claim confirmed, points moved once.", rejected: "Claim rejected.",
    adminTitle: "Admin", adminSub: "All pending claims and all accounts.",
    adminEmpty: "Nothing waiting.", usersTitle: "Accounts", ban: "Suspend", unban: "Restore",
    leftReportLabel: "Left the channel", leftReportPoints: "{n} points clawed back",
    leftReportAuto: "automatic (bot check)", leftReportOwner: "listing owner",
    leftReportsCount: "Left reports",
    errRewardMin: "The minimum reward for a task is {n} points.",
    bannedTag: "suspended", banDone: "Account updated.",
    profileTitle: "Profile", profileSub: "Your details and points.",
    points: "Your points", howTitle: "How points work",
    howBody: "When a listing owner confirms your proof, the points move to you once, from the reward already held for it. The owner has 24 hours to review; if they do not, it is approved automatically and you still get the points.",
    telegramLabel: "Telegram username (optional)", saveProfile: "Save details", profileSaved: "Your details are saved.",
    loading: "One moment…", anonNote: "You are signed out. Sign in to see listings.",
    rewardUnit: "points", by: "Owner", proofLabel: "Proof:",
    refresh: "Refresh", forbidden: "Not allowed."
  }
};

let lang = "ar";
try { const s = localStorage.getItem("ecx.lang"); if (s === "ar" || s === "en") lang = s; } catch (e) {}
const t = (k) => (STR[lang] && STR[lang][k]) || STR.ar[k] || k;

/* ---------------- state ---------------- */
const state = { session: null, profile: null, isAdmin: false, tab: "browse", cache: {}, banned: false, refCode: "", invite: null,
  browse: { q: "", sort: "new", type: "all" }, browseCache: null, installEvent: null };

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  state.installEvent = event;
  if (state.session && state.tab === "profile") renderPanel();
});
try { const r = new URLSearchParams(location.search).get("ref"); if (r) state.refCode = r.trim().toUpperCase(); } catch (e) {}

const BUILD = (document.querySelector('meta[name="ecx-build"]') || {}).content || "";
const $ = (sel, root = document) => root.querySelector(sel);

/* keep the modal inside the visible area when the phone keyboard opens */
function syncViewport() {
  const vv = window.visualViewport;
  const h = vv ? vv.height : window.innerHeight;
  const top = vv ? vv.offsetTop : 0;
  const root = document.documentElement;
  root.style.setProperty("--vv-h", Math.round(h) + "px");
  root.style.setProperty("--vv-top", Math.round(top) + "px");
}
window.addEventListener("resize", syncViewport);
window.addEventListener("orientationchange", syncViewport);
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", syncViewport);
  window.visualViewport.addEventListener("scroll", syncViewport);
}
syncViewport();
const el = (tag, attrs = {}, html = "") => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === true) node.setAttribute(k, "");
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  if (html) node.innerHTML = html;
  return node;
};
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (iso) => { try { return new Date(iso).toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", { day: "numeric", month: "short" }); } catch (e) { return ""; } };

/* ---------------- i18n paint ---------------- */
function applyLang(next) {
  lang = next === "en" ? "en" : "ar";
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const key = node.getAttribute("data-i18n");
    const val = t(key);
    if (typeof val === "string") node.textContent = val;
  });
  document.querySelectorAll(".lang-btn").forEach((b) => b.setAttribute("aria-pressed", b.getAttribute("data-lang") === lang ? "true" : "false"));
  $("#auth-submit").textContent = authMode === "signup" ? t("signUp") : t("signIn");
  if (state.session) { updateBalance(); renderTabs(); renderPanel(); }
}

/* ---------------- toast / errors ---------------- */
let toastTimer = null;
function toast(message, isError = false) {
  const box = $("#toast");
  box.textContent = message;
  const overSheet = !!document.getElementById("modal");
  box.className = "toast show" + (isError ? " err" : "") + (overSheet ? " over-sheet" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.className = "toast"; }, 4200);
}

function mapError(error) {
  const raw = (error && (error.message || error.error_description || error.msg)) || "";
  const code = (error && (error.code || error.error_code)) || "";
  if (/Invalid login credentials/i.test(raw)) return t("errCredentials");
  if (/already registered|already been registered/i.test(raw)) return t("errEmailTaken");
  if (/Password should be at least|weak_password/i.test(raw) || code === "weak_password") return t("errWeakPassword");
  if (/Email not confirmed/i.test(raw)) return t("errEmailNotConfirmed");
  if (/rate limit|over_email_send_rate_limit|too many/i.test(raw) || code === "over_email_send_rate_limit") return t("errRateLimit");
  if (/permission denied|row-level security|42501/i.test(raw) || code === "42501") return t("errPermission");
  if (/banned|is_banned/i.test(raw)) return t("errBanned");
  if (/not enough points/i.test(raw)) return t("errNoPoints");
  if (/reward not held/i.test(raw)) return t("errRewardNotHeld");
  if (/listing is full/i.test(raw)) return t("errListingFull");
  if (/one listing per account/i.test(raw)) return t("errOneListing");
  if (/listing limit reached/i.test(raw)) return t("errListingLimit").replace("{n}", String(state.maxListings || ""));
  if (/pending claim/i.test(raw)) return t("errPendingClaim");
  if (/already paid/i.test(raw)) return t("errAlreadyPaid");
  if (/claim your own listing|claimant owns this listing/i.test(raw)) return t("errSelfClaim");
  if (/already submitted this channel/i.test(raw)) return t("errPromoDupChannel");
  if (/already submitted this post/i.test(raw)) return t("errPromoDupPost");
  if (/only an admin|not allowed/i.test(raw)) return t("errNotAdmin");
  if (/Failed to fetch|NetworkError|Load failed/i.test(raw)) return t("errNetwork");
  console.warn("[easy-cash]", raw || error);
  return t("errGeneric");
}

/* ---------------- auth ---------------- */
let authMode = "signin";
function showResend(email) {
  const box = $("#auth-resend");
  if (!box) return;
  if (!email) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = `<button type="button" class="btn ghost sm" id="resend-btn">${esc(t("resendConfirm"))}</button>`;
  const btn = document.getElementById("resend-btn");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    const { error } = await sb.auth.resend({ type: "signup", email, options: { emailRedirectTo: "https://easy-cash-exchange.surge.sh/" } });
    if (error) { authMsg(mapError(error), "err"); btn.disabled = false; return; }
    authMsg(t("resendSent"), "ok");
    setTimeout(() => { btn.disabled = false; }, 60000);
  });
}

const authMsg = (text, kind = "") => { if (state.banned && kind !== "err") return; const box = $("#auth-msg"); box.textContent = text; box.className = "msg " + kind; };

document.querySelectorAll(".seg button").forEach((btn) => {
  btn.addEventListener("click", () => {
    authMode = btn.getAttribute("data-mode");
    document.querySelectorAll(".seg button").forEach((b) => {
      const on = b === btn;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    $("#signup-extra").hidden = authMode !== "signup";
    $("#auth-submit").textContent = authMode === "signup" ? t("signUp") : t("signIn");
    $("#password").setAttribute("autocomplete", authMode === "signup" ? "new-password" : "current-password");
    authMsg("");
  });
});

$("#auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = $("#email").value.trim();
  const password = $("#password").value;
  const displayName = $("#displayname").value.trim();
  const submit = $("#auth-submit");
  submit.disabled = true;
  state.banned = false;
  authMsg(t("loading"));
  try {
    if (authMode === "signup") {
      const { data, error } = await sb.auth.signUp({
        email, password,
        options: {
          data: { display_name: displayName || email.split("@")[0], invite_code: state.refCode || null },
          emailRedirectTo: "https://easy-cash-exchange.surge.sh/"
        }
      });
      if (error) throw error;
      if (!data.session) {
        try { localStorage.setItem("ecx.pending", email); } catch (e) {}
        authMsg(t("confirmSent"), "ok");
        showResend(email);
      }
      else { authMsg("", ""); }
    } else {
      const { error } = await sb.auth.signInWithPassword({ email, password });
      if (error) throw error;
      authMsg("");
    }
  } catch (error) {
    authMsg(mapError(error), "err");
  } finally {
    submit.disabled = false;
  }
});

$("#signout").addEventListener("click", async () => {
  await sb.auth.signOut();
  state.cache = {};
  toast(t("signOut"));
});

document.querySelectorAll(".lang-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    applyLang(btn.getAttribute("data-lang"));
    try { localStorage.setItem("ecx.lang", lang); } catch (e) {}
  });
});

/* ---------------- data ---------------- */
async function loadProfile() {
  const uid = state.session.user.id;
  const { data, error } = await sb.from("profiles").select("id,display_name,telegram_username,points,is_banned,invite_code").eq("id", uid).maybeSingle();
  if (error) { console.warn(error); return null; }
  if (!data) {
    const fallback = (state.session.user.email || "member").split("@")[0];
    const { data: created } = await sb.from("profiles").insert({ id: uid, display_name: fallback }).select("id,display_name,telegram_username,points,is_banned,invite_code").maybeSingle();
    return created || null;
  }
  return data;
}

async function loadAdmin() {
  const { data } = await sb.from("admins").select("user_id").eq("user_id", state.session.user.id).maybeSingle();
  return !!data;
}

const typeIcon = (type) => (type === "channel" ? "📣" : type === "group" ? "👥" : "🤖");
const tagClass = (status) => (status === "pending_review" ? "pending" : status === "confirmed" ? "confirmed" : status === "rejected" ? "rejected" : status === "active" ? "confirmed" : "pending");
function updateBalance() {
  const box = document.getElementById("balance");
  if (!box) return;
  const pts = state.profile && state.profile.points;
  box.hidden = pts == null;
  if (pts != null) box.innerHTML = `<b>${esc(String(pts))}</b> ${esc(t("rewardUnit"))}`;
}
const typeLabel = (type) => (type === "channel" ? t("typeChannel") : type === "group" ? t("typeGroup") : t("typeBot"));
const statusLabel = (s) => (s === "active" ? t("statusActive") : s === "paused" ? t("statusPaused") : s === "completed" ? t("statusCompleted") : s);
function claimStatusLabel(s) {
  if (s === "pending_review") return lang === "ar" ? "مستنية مراجعة" : "Pending review";
  if (s === "confirmed") return lang === "ar" ? "اتأكدت" : "Confirmed";
  if (s === "rejected") return lang === "ar" ? "اترفضت" : "Rejected";
  return s;
}

/* ---------------- tabs ---------------- */
const TABS = ["browse", "mine", "claims", "review", "profile"];
function renderTabs() {
  const tabs = TABS.slice();
  if (state.isAdmin) tabs.push("promo");
  if (state.isAdmin) tabs.push("admin");
  const nav = $("#tabs");
  nav.innerHTML = "";
  const labels = { browse: "tabBrowse", mine: "tabMine", claims: "tabClaims", review: "tabReview", promo: "tabPromo", admin: "tabAdmin", profile: "tabProfile" };
  tabs.forEach((key) => {
    const btn = el("button", { type: "button", "data-tab": key, class: state.tab === key ? "on" : "", "aria-current": state.tab === key ? "page" : "false" });
    btn.textContent = t(labels[key]);
    nav.appendChild(btn);
  });
  nav.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { state.tab = b.getAttribute("data-tab"); renderTabs(); renderPanel(); }));
  const activeTab = nav.querySelector("button.on");
  if (activeTab) { try { activeTab.scrollIntoView({ block: "nearest", inline: "center" }); } catch (e) {} }
}

/* ---------------- views ---------------- */
function itemCard(inner) { return `<div class="item">${inner}</div>`; }

function skeletonCards(n) {
  return `<div class="sk-wrap" aria-hidden="true">${Array.from({ length: n || 3 }).map(() => `<div class="sk-card"><div class="sk-line w45"></div><div class="sk-line w75"></div><div class="sk-line w60"></div></div>`).join("")}</div>`;
}
async function renderPanel() {
  const panel = $("#panel");
  panel.setAttribute("aria-busy", "true");
  panel.innerHTML = skeletonCards(3);
  try {
    if (state.tab === "browse") return await renderBrowse(panel);
    if (state.tab === "mine") return await renderMine(panel);
    if (state.tab === "claims") return await renderClaims(panel);
    if (state.tab === "review") return await renderReview(panel, false);
    if (state.tab === "promo") return await renderPromoAdmin(panel);
    if (state.tab === "admin") return await renderAdmin(panel);
    if (state.tab === "profile") return await renderProfile(panel);
  } catch (error) {
    panel.innerHTML = `<p class="msg err">${esc(mapError(error))}</p>`;
  } finally {
    panel.removeAttribute("aria-busy");
  }
}

async function loadListingStats(ids) {
  const { data } = await sb.rpc("listing_stats");
  const map = {};
  (data || []).forEach((r) => { map[r.listing_id] = { confirmed: r.confirmed_count, pending: r.pending_count }; });
  return map;
}
function statsLine(st, id) {
  const s2 = st[id] || { confirmed: 0, pending: 0 };
  return `<span class="stat-mini">${esc(t("statsConfirmed"))} <b>${s2.confirmed}</b></span><span class="stat-dot" aria-hidden="true">·</span><span class="stat-mini">${esc(t("statsPending"))} <b>${s2.pending}</b></span>`;
}
const openLabel = (type) => (type === "channel" ? t("openChannel") : type === "group" ? t("openGroup") : t("openBot"));
const refHref = (ref) => (ref.startsWith("http") ? ref : "https://t.me/" + ref.replace(/^@/, ""));
const refShort = (ref) => ref.replace(/^https?:\/\/(t\.me|telegram\.me)\//i, "").replace(/^@/, "");

async function renderBrowse(panel) {
  const uid = state.session.user.id;
  const { data: listings, error } = await sb.from("listings")
    .select("id,title,type,telegram_ref,required_action,reward_points,created_at,owner_id,is_pinned,note,slots_total,slots_taken")
    .eq("status", "active")
    .order("is_pinned", { ascending: false }).order("created_at", { ascending: false }).limit(60);
  if (error) throw error;
  const { data: mineClaims } = await sb.from("claims").select("listing_id").eq("claimant_id", uid);
  const claimed = new Set((mineClaims || []).map((c) => c.listing_id));
  const stats = await loadListingStats((listings || []).map((l) => l.id));
  state.browseCache = { listings: listings || [], claimed, stats };
  paintBrowse(panel);
}

function browseRows() {
  const cache = state.browseCache || { listings: [], claimed: new Set(), stats: {} };
  const f = state.browse;
  const q = (f.q || "").trim().toLowerCase();
  let rows = cache.listings.slice();
  if (f.type && f.type !== "all") rows = rows.filter((l) => l.type === f.type);
  if (q) {
    rows = rows.filter((l) => [l.title, l.required_action, l.note || "", refShort(l.telegram_ref)].join(" ").toLowerCase().includes(q));
  }
  const pinned = (l) => (l.is_pinned ? 1 : 0);
  const mine = (l) => (state.session && l.owner_id === state.session.user.id ? 1 : 0);
  const lead = (a, b) => pinned(b) - pinned(a) || mine(b) - mine(a);
  if (f.sort === "high") rows.sort((a, b) => lead(a, b) || b.reward_points - a.reward_points);
  else if (f.sort === "low") rows.sort((a, b) => lead(a, b) || a.reward_points - b.reward_points);
  else rows.sort((a, b) => lead(a, b) || String(b.created_at).localeCompare(String(a.created_at)));
  return { rows, claimed: cache.claimed, stats: cache.stats, all: cache.listings };
}

function listingCard(l, claimed, stats) {
  const mine = !!(state.session && l.owner_id === state.session.user.id);
  const done = claimed.has(l.id);
  return `<article class="item">
    <div class="item-head">
      <div class="item-icon" aria-hidden="true">${typeIcon(l.type)}</div>
      <div class="item-main">
        <div class="item-title">${l.is_pinned ? `<span class="tag pinned">${esc(t("pinnedTag"))}</span>` : ""}${esc(l.title)}</div>
        <div class="item-meta">${esc(typeLabel(l.type))} · ${esc(refShort(l.telegram_ref))}</div>
      </div>
      <span class="reward">${esc(String(l.reward_points))} ${esc(t("rewardUnit"))}</span>
    </div>
    <p class="item-body">${esc(l.required_action)}</p>
    ${l.note ? `<p class="item-note">${esc(l.note)}</p>` : ""}
    <p class="item-stats">${statsLine(stats, l.id)}${Number(l.slots_total || 1) > 1 ? " · " + esc(t("slotsLeft").replace("{left}", String(Math.max(0, Number(l.slots_total) - Number(l.slots_taken || 0)))).replace("{total}", String(l.slots_total))) : ""}</p>
    <div class="item-foot">
      <a class="btn ghost sm" href="${esc(refHref(l.telegram_ref))}" target="_blank" rel="noopener">${esc(openLabel(l.type))}</a>
      ${mine ? `<span class="tag">${esc(t("yourListing"))}</span>`
        : done ? `<span class="tag confirmed">${esc(t("alreadyClaimed"))}</span>`
        : `<button class="btn primary sm" data-action="claim" data-id="${esc(l.id)}">${esc(t("claimBtn"))}</button>`}
    </div>
  </article>`;
}

function paintBrowse(panel) {
  const f = state.browse;
  const { rows, claimed, stats, all } = browseRows();
  let html = `<div class="page-head"><h2 class="section-title">${esc(t("browseTitle"))}</h2>
      <button type="button" class="btn ghost sm" data-action="share-site">${esc(t("shareSite"))}</button>
    </div><p class="section-sub">${esc(t("browseSub"))}</p>`;

  if (!all.length) {
    const cappedNow = !state.isAdmin && (state.myActiveCount || 0) >= (state.maxListings || 0);
    html += `<div class="empty empty-action">
      <b>${esc(t("browseEmpty"))}</b>
      <p class="empty-hint">${esc(cappedNow ? t("browseEmptyHasListing") : t("browseEmptyHint"))}</p>
      <div class="empty-actions">
        ${cappedNow
          ? `<button class="btn primary" data-action="go-mine">${esc(t("goMine"))}</button>`
          : `<button class="btn primary" data-action="listing-new">${esc(t("addListing"))}</button>`}
        <button class="btn ghost" data-action="copy-invite">${esc(t("copyInvite"))}</button>
      </div>
    </div>
    <p class="muted note-line">${esc(t("statsHint"))}</p>`;
    panel.innerHTML = html;
    return;
  }

  html += `<div class="browse-tools">
    <input id="b-q" type="search" value="${esc(f.q)}" placeholder="${esc(t("searchPh"))}" aria-label="${esc(t("searchPh"))}">
    <div class="chips" role="group" aria-label="${esc(t("filterType"))}">
      ${[["all", t("filterAll")], ["channel", t("typeChannel")], ["group", t("typeGroup")], ["bot", t("typeBot")]].map(([value, label]) =>
        `<button type="button" class="chip${f.type === value ? " on" : ""}" data-btype="${value}" aria-pressed="${f.type === value ? "true" : "false"}">${esc(label)}</button>`).join("")}
    </div>
    <select id="b-sort" aria-label="${esc(t("sortLabel"))}">
      <option value="new"${f.sort === "new" ? " selected" : ""}>${esc(t("sortNew"))}</option>
      <option value="high"${f.sort === "high" ? " selected" : ""}>${esc(t("sortHigh"))}</option>
      <option value="low"${f.sort === "low" ? " selected" : ""}>${esc(t("sortLow"))}</option>
    </select>
  </div>`;

  if (!rows.length) {
    html += `<div class="empty"><b>${esc(t("noResults"))}</b>
      <p class="empty-hint">${esc(t("noResultsHint"))}</p>
      <button class="btn ghost" data-action="clear-filters" style="margin-top:10px">${esc(t("clearFilters"))}</button></div>`;
  } else {
    html += `<p class="muted note-line">${esc(t("statsHint"))}</p>`;
    html += rows.map((l) => listingCard(l, claimed, stats)).join("");
  }
  panel.innerHTML = html;
  bindBrowse(panel);
}

function bindBrowse(panel) {
  const q = $("#b-q", panel);
  if (q) {
    let timer = null;
    q.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        state.browse.q = q.value;
        paintBrowse(panel);
        const fresh = $("#b-q", panel);
        if (fresh) { fresh.focus(); try { fresh.setSelectionRange(fresh.value.length, fresh.value.length); } catch (e) {} }
      }, 200);
    });
  }
  const sel = $("#b-sort", panel);
  if (sel) sel.addEventListener("change", () => { state.browse.sort = sel.value; paintBrowse(panel); });
  panel.querySelectorAll("[data-btype]").forEach((btn) => {
    btn.addEventListener("click", () => { state.browse.type = btn.getAttribute("data-btype"); paintBrowse(panel); });
  });
}

async function shareOrCopy(url, title) {
  try {
    if (navigator.share) { await navigator.share({ title, url }); return; }
  } catch (e) {
    if (e && e.name === "AbortError") return;
  }
  try {
    await Promise.race([
      navigator.clipboard.writeText(url),
      new Promise((_, reject) => setTimeout(() => reject(new Error("clipboard timeout")), 1200))
    ]);
    toast(t("shareCopied"));
  } catch (e) { toast(url); }
}

async function renderMine(panel) {
  const uid = state.session.user.id;
  const { data: listings, error } = await sb.from("listings").select("id,title,type,telegram_ref,required_action,reward_points,status,created_at,is_permanent,slots_total,slots_taken").eq("owner_id", uid).order("created_at", { ascending: false });
  if (error) throw error;
  const ids = (listings || []).map((l) => l.id);
  const stats = await loadListingStats(ids);

  const capped = !state.isAdmin && (state.myActiveCount || 0) >= (state.maxListings || 0);
  const capLine = state.isAdmin ? "" : `<p class="muted" style="font-size:12px;margin-top:2px">${esc(t("listingCapNote").replace("{n}", String(state.maxListings || "")))}</p>`;
  let html = `<div class="page-head">
      <div>
        <h2 class="section-title">${esc(t("mineTitle"))}</h2>
        <p class="section-sub">${esc(t("mineSub"))}</p>
      </div>
      ${capped ? "" : `<button class="btn primary sm" data-action="listing-new">${esc(t("addListing"))}</button>`}
    </div>${capLine}<p class="muted" style="font-size:12px;margin-top:4px">${esc(t("statsHint"))}</p>`;
  if (!listings || !listings.length) {
    html += `<div class="empty"><b>${esc(t("mineNone"))}</b>${esc(t("mineEmptyHint"))}</div>`;
    html += `<button class="btn primary block" data-action="listing-new" style="margin-top:12px">${esc(t("addListing"))}</button>`;
  } else {
    html += listings.map((l) => `<article class="item">
      <div class="item-head">
        <div class="item-icon" aria-hidden="true">${typeIcon(l.type)}</div>
        <div class="item-main">
          <div class="item-title">${esc(l.title)}</div>
          <div class="item-meta">${l.is_permanent ? `<span class="tag pinned">${esc(t("permTag"))}</span> ` : ""}<span class="tag ${esc(tagClass(l.status))}">${esc(statusLabel(l.status))}</span> ${esc(typeLabel(l.type))} · ${esc(refShort(l.telegram_ref))}</div>
        </div>
        <span class="reward">${esc(String(l.reward_points))} ${esc(t("rewardUnit"))}</span>
      </div>
      <p class="item-body">${esc(l.required_action)}</p>
      <p class="item-stats">${statsLine(stats, l.id)}${Number(l.slots_total || 1) > 1 ? " · " + esc(t("slotsLeft").replace("{left}", String(Math.max(0, Number(l.slots_total) - Number(l.slots_taken || 0)))).replace("{total}", String(l.slots_total))) : ""}</p>
      ${l.is_permanent ? `<p class="perm-note">${esc(t("permNote"))}</p>` : ""}
      <div class="item-foot">
        <button class="btn ghost sm" data-action="listing-edit" data-id="${esc(l.id)}">${esc(t("editListing"))}</button>
        ${l.is_permanent ? "" : `<button class="btn ghost sm" data-action="listing-toggle" data-id="${esc(l.id)}" data-status="${esc(l.status)}">${esc(l.status === "active" ? t("pauseListing") : t("resumeListing"))}</button>
        <button class="btn danger sm" data-action="listing-delete" data-id="${esc(l.id)}">${esc(t("deleteListing"))}</button>`}
      </div>
    </article>`).join("");
  }
  panel.innerHTML = html;
}

async function renderClaims(panel) {
  const uid = state.session.user.id;
  const { data: claims, error } = await sb.from("claims").select("id,listing_id,status,proof_text,created_at,reviewed_at").eq("claimant_id", uid).order("created_at", { ascending: false }).limit(60);
  if (error) throw error;
  const ids = [...new Set((claims || []).map((c) => c.listing_id))];
  let titles = {}, rewards = {};
  if (ids.length) {
    const { data: listings } = await sb.from("listings").select("id,title,reward_points").in("id", ids);
    (listings || []).forEach((l) => { titles[l.id] = l.title; rewards[l.id] = l.reward_points; });
  }
  let html = `<h2 class="section-title">${esc(t("claimsTitle"))}</h2><p class="section-sub">${esc(t("claimsSub"))}</p>`;
  if (!claims || !claims.length) html += `<div class="empty"><b>${esc(t("claimsEmpty"))}</b>${esc(t("claimsEmptyHint"))}</div>`;
  else html += claims.map((c) => itemCard(`
      <div class="item-head">
        <div class="item-icon" aria-hidden="true">🧾</div>
        <div style="flex:1;min-width:0">
          <div class="item-title">${esc(titles[c.listing_id] || (lang === "ar" ? "إعلان مش متاح" : "Listing unavailable"))}</div>
          <div class="item-meta">${esc(fmtDate(c.created_at))}</div>
        </div>
        <span class="tag ${esc(tagClass(c.status))}">${esc(claimStatusLabel(c.status))}</span>
      </div>
      ${c.proof_text ? `<p class="item-body">${esc(t("proofLabel"))} ${esc(c.proof_text)}</p>` : ""}
      <p class="item-meta">${esc(t("pointsEarned"))}: ${esc(String(c.status === "confirmed" ? (rewards[c.listing_id] || 0) : 0))}</p>`)).join("");
  panel.innerHTML = html;
}

async function renderReview(panel, adminMode) {
  const uid = state.session.user.id;
  let query = sb.from("claims").select("id,listing_id,claimant_id,status,proof_text,proof_image_path,created_at,left_reported_at,left_reported_by,clawback_points,left_report_source");
  if (!adminMode) {
    const { data: mine } = await sb.from("listings").select("id").eq("owner_id", uid);
    const ids = (mine || []).map((l) => l.id);
    if (!ids.length) {
      panel.innerHTML = `<h2 class="section-title">${esc(t("reviewTitle"))}</h2><p class="section-sub">${esc(t("reviewSub"))}</p><div class="empty"><b>${esc(t("reviewEmpty"))}</b>${esc(t("reviewEmptyHint"))}</div>`;
      return;
    }
    query = query.in("listing_id", ids);
  }
  const { data: claims, error } = await query.order("created_at", { ascending: false }).limit(100);
  if (error) throw error;

  const listingIds = [...new Set((claims || []).map((c) => c.listing_id))];
  const userIds = [...new Set((claims || []).flatMap((c) => [c.claimant_id, c.left_reported_by]).filter(Boolean))];
  let titles = {}, names = {};
  if (listingIds.length) {
    const { data: listings } = await sb.from("listings").select("id,title,reward_points").in("id", listingIds);
    (listings || []).forEach((l) => { titles[l.id] = l.title + " · " + l.reward_points + " " + t("rewardUnit"); });
  }
  if (userIds.length) {
    const { data: profiles } = await sb.from("profiles").select("id,display_name").in("id", userIds);
    (profiles || []).forEach((p) => { names[p.id] = p.display_name; });
  }
  const pending = (claims || []).filter((c) => c.status === "pending_review");
  const rest = (claims || []).filter((c) => c.status !== "pending_review");

  const card = (c) => {
    const who = names[c.claimant_id] || c.claimant_id.slice(0, 8);
    const initial = (who || "?").trim().charAt(0).toUpperCase();
    return `<article class="inbox-row">
      <div class="avatar" aria-hidden="true">${esc(initial)}</div>
      <div class="inbox-body">
        <div class="item-title">${esc(who)}</div>
        <div class="item-meta">${esc(titles[c.listing_id] || (lang === "ar" ? "إعلان" : "Listing"))} · ${esc(fmtDate(c.created_at))}</div>
        ${c.proof_text ? `<p class="inbox-proof">${esc(c.proof_text)}</p>` : ""}
        ${c.left_reported_at ? `<p class="inbox-proof">🚫 ${esc(t("leftReportLabel"))}: ${esc(t("leftReportPoints").replace("{n}", String(c.clawback_points || 0)))} · ${esc(c.left_report_source === "auto" ? t("leftReportAuto") : (names[c.left_reported_by] || t("leftReportOwner")))} · ${esc(fmtDate(c.left_reported_at))}</p>` : ""}
        <div class="inbox-actions">
          ${c.proof_image_path ? `<button class="btn ghost sm" data-action="proof-view" data-path="${esc(c.proof_image_path)}">${esc(t("proofShot"))}</button>` : ""}
          ${c.status === "pending_review" ? `<button class="btn primary sm" data-action="approve" data-id="${esc(c.id)}">${esc(t("approve"))}</button>
          <button class="btn danger sm" data-action="reject" data-id="${esc(c.id)}">${esc(t("reject"))}</button>` : ""}
        </div>
      </div>
      <span class="tag ${esc(tagClass(c.status))}">${esc(claimStatusLabel(c.status))}</span>
    </article>`;
  };

  const leftCount = (claims || []).filter((c) => c.left_reported_at).length;
  panel.innerHTML = `<h2 class="section-title">${esc(adminMode ? t("adminTitle") : t("reviewTitle"))}</h2>
    <p class="section-sub">${esc(adminMode ? t("adminSub") : t("reviewSub"))}</p>
    ${adminMode && leftCount ? `<p class="section-sub">🚫 ${esc(t("leftReportsCount"))}: ${esc(String(leftCount))}</p>` : ""}
    ${pending.length ? `<div class="inbox">${pending.map(card).join("")}</div>` : `<div class="empty"><b>${esc(t("reviewEmpty"))}</b>${esc(t("reviewEmptyHint"))}</div>`}
    ${rest.length ? `<h3 class="section-title" style="margin-top:var(--s-3);font-size:16px">${esc(lang === "ar" ? "اتعامل معاها" : "Already handled")}</h3><div class="inbox">${rest.slice(0, 20).map(card).join("")}</div>` : ""}`;
}

async function renderAdmin(panel) {
  await renderReview(panel, true);
  try {
    const { data: orders } = await sb.from("promo_orders")
      .select("id,channel_name,channel_link,package_size,price_usd,contact,status,reject_reason,created_at")
      .order("created_at", { ascending: false }).limit(100);
    const list = orders || [];
    const block = `<h3 class="section-title" style="margin-top:var(--s-3);font-size:16px">${esc(t("pkAdminTitle"))}</h3>
      ${list.length ? list.map((o) => `<div class="pkg-order">
        <div class="pkg-order-top"><b>${esc(o.channel_name)}</b><span class="pkg-badge s-${esc(o.status)}">${esc(pkStatusLabel(o.status))}</span></div>
        <p class="muted" style="font-size:13px;margin-top:4px">${esc(t("pkMembers").replace("{n}", String(o.package_size)))} · ${esc(t("pkPrice").replace("{n}", String(o.price_usd)))} · <a href="${esc(o.channel_link)}" target="_blank" rel="noopener">${esc(o.channel_link)}</a>${o.contact ? " · " + esc(o.contact) : ""}</p>
        <div class="row" style="margin-top:8px">
          ${o.status === "pending" ? `<button class="btn primary sm" data-action="pk-approve" data-id="${esc(o.id)}">${esc(t("pkApprove"))}</button>
          <button class="btn danger sm" data-action="pk-reject" data-id="${esc(o.id)}">${esc(t("pkReject"))}</button>` : ""}
          ${o.status === "approved" ? `<button class="btn primary sm" data-action="pk-paid" data-id="${esc(o.id)}">${esc(t("pkMarkPaid"))}</button>` : ""}
        </div>
      </div>`).join("") : `<p class="muted" style="font-size:13px">${esc(t("pkAdminEmpty"))}</p>`}`;
    panel.innerHTML = block + panel.innerHTML;
  } catch (e) { /* the orders block is optional */ }
  const { data: stats } = await sb.rpc("admin_stats");
  if (stats) {
    const cell = (label, value) => `<div class="stat-cell"><b>${esc(String(value))}</b><span>${esc(label)}</span></div>`;
    panel.innerHTML += `<h3 class="section-title" style="margin-top:var(--s-3);font-size:16px">${esc(t("statsTitle"))}</h3>
      <div class="stat-grid">
        ${cell(t("statTotalUsers"), stats.total_users)}
        ${cell(t("statUsersToday"), stats.users_today)}
        ${cell(t("statVisitsTotal"), stats.visits_total)}
        ${cell(t("statVisitsToday"), stats.visits_today)}
        ${cell(t("statReferred"), stats.referred_users)}
        ${cell(t("statMyRefTotal"), stats.my_referrals_total)}
        ${cell(t("statMyRefToday"), stats.my_referrals_today)}
        ${cell(t("statMyRefPoints"), stats.my_referral_points)}
      </div>
      <p class="muted" style="font-size:12px;margin-top:6px">${esc(t("statsNote"))}</p>
      <p class="muted" style="font-size:12px;margin-top:2px">${esc(t("refCapNote").replace("{cap}", String(stats.referral_cap == null ? "" : stats.referral_cap)))}</p>`;
  }
  const { data: profiles } = await sb.from("profiles").select("id,display_name,telegram_username,points,is_banned").order("points", { ascending: false }).limit(100);
  const list = (profiles || []).map((p) => `
      <div class="table-row">
        <div class="who">
          <b>${esc(p.display_name)} ${p.is_banned ? `<span class="tag rejected">${esc(t("bannedTag"))}</span>` : ""}</b>
          <span>${p.telegram_username ? "@" + esc(p.telegram_username) + " · " : ""}${esc(String(p.points))} ${esc(t("rewardUnit"))}</span>
        </div>
        <div class="table-actions">
          <input id="gp-${esc(p.id)}" type="number" min="1" step="1" inputmode="numeric" aria-label="${esc(t("grantTitle"))}" placeholder="${esc(t("grantPh"))}">
          <button class="btn ghost sm" data-action="grant" data-id="${esc(p.id)}">${esc(t("grant"))}</button>
          <button class="btn ${p.is_banned ? "ghost" : "danger"} sm" data-action="ban" data-id="${esc(p.id)}" data-banned="${p.is_banned ? "1" : "0"}">${esc(p.is_banned ? t("unban") : t("ban"))}</button>
        </div>
      </div>`).join("");
  panel.innerHTML += `<h3 class="section-title" style="margin-top:var(--s-3);font-size:16px">${esc(t("usersTitle"))}</h3>${list ? `<div class="table">${list}</div>` : `<div class="empty">${esc(t("adminEmpty"))}</div>`}`;
  updateBalance();
}

function inviteLink() {
  const code = (state.profile && state.profile.invite_code) || "";
  return code ? `https://easy-cash-exchange.surge.sh/?ref=${code}` : "https://easy-cash-exchange.surge.sh";
}
async function loadInvite() {
  const uid = state.session && state.session.user ? state.session.user.id : null;
  if (!uid) return null;
  const { data } = await sb.from("referrals").select("bonus").eq("inviter_id", uid);
  const rows = data || [];
  return { count: rows.length, points: rows.reduce((a, r) => a + (r.bonus || 0), 0) };
}
async function renderProfile(panel) {
  const p = state.profile || {};
  state.invite = await loadInvite();
  panel.innerHTML = `<h2 class="section-title">${esc(t("profileTitle"))}</h2><p class="section-sub">${esc(t("profileSub"))}</p>
    <div class="card">
      <div class="stat">
        <div><b>${esc(String(p.points == null ? 0 : p.points))}</b><span>${esc(t("points"))}</span></div>
      </div>
      <label for="p-name">${esc(t("displayName"))}</label>
      <input id="p-name" maxlength="40" value="${esc(p.display_name || "")}">
      <label for="p-tg">${esc(t("telegramLabel"))}</label>
      <input id="p-tg" maxlength="32" value="${esc(p.telegram_username || "")}" placeholder="username">
      <button class="btn primary block" data-action="profile-save" style="margin-top:14px">${esc(t("saveProfile"))}</button>
    </div>
    <div class="card" style="margin-top:12px">
      <h3 style="font-size:16px;font-weight:700">${esc(t("inviteTitle"))}</h3>
      <p class="muted" style="margin-top:6px;font-size:13px">${esc(t("inviteSub").replace("{bonus}", String(state.referralBonus || 0)))}</p>
      <div class="invite-box" style="margin-top:12px">
        <input id="invite-link" readonly dir="ltr" value="${esc(inviteLink())}" aria-label="${esc(t("inviteTitle"))}" style="font-family:ui-monospace,monospace;font-size:12px;text-align:left">
      </div>
      <button class="btn ghost block" data-action="copy-invite" style="margin-top:10px">${esc(t("inviteCopy"))}</button>
      <button class="btn ghost block" data-action="share-invite" style="margin-top:8px">${esc(t("shareInvite"))}</button>
      ${state.installEvent ? `<button class="btn primary block" data-action="install" style="margin-top:8px">${esc(t("installApp"))}</button>` : ""}
      <p class="muted" style="margin-top:10px;font-size:13px">${esc(t("inviteStats").replace("{n}", String((state.invite && state.invite.count) || 0)).replace("{pts}", String((state.invite && state.invite.points) || 0)))}</p>
    </div>
    <div class="card" style="margin-top:12px">
      <h3 style="font-size:16px;font-weight:700">${esc(t("promoMine"))}</h3>
      <div style="margin-top:10px">${promoRows(await myPromos().catch(() => []))}</div>
      <a class="btn ghost block" href="#promo" style="margin-top:10px">${esc(t("promoLink"))}</a>
      <a class="btn ghost block" href="#packages" style="margin-top:8px">${esc(t("pkLink"))}</a>
    </div>
    <div class="card" style="margin-top:12px">
      <h3 style="font-size:16px;font-weight:700">${esc(t("howTitle"))}</h3>
      <p class="muted" style="margin-top:6px">${esc(t("howBody"))}</p>
      <p class="muted" style="margin-top:6px">${esc(t("starterNote").replace("{starter}", String(state.starterPoints || 0)))}</p>
    </div>
    ${BUILD ? `<p class="muted" style="font-size:11px;margin-top:12px;text-align:center">${esc(lang === "ar" ? "الإصدار" : "Version")} ${esc(BUILD)}</p>` : ""}`;
}

/* ---------------- modal ---------------- */
function openClaimModal(listingId) {
  const wrap = el("div", { class: "modal", id: "modal" });
  wrap.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="claim-title">
    <div class="sheet-body">
    <h2 id="claim-title">${esc(t("claimTitle"))}</h2>
    <label for="c-text">${esc(t("proofText"))}</label>
    <textarea id="c-text" maxlength="1000" placeholder="${esc(t("proofTextPh"))}"></textarea>
    <label for="c-file">${esc(t("proofShot"))}</label>
    <input id="c-file" type="file" accept="image/*">
    <p class="muted" style="font-size:13px">${esc(t("proofShotHint"))}</p>
    <p class="muted" style="font-size:13px">${esc(t("autoNote"))}</p>
    </div>
    <div class="row">
      <button class="btn ghost" data-action="modal-close">${esc(t("cancel"))}</button>
      <button class="btn primary" data-action="claim-send" data-id="${esc(listingId)}">${esc(t("send"))}</button>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
  $("#c-text", wrap).focus();
}

async function sendClaim(listingId, button) {
  const text = $("#c-text") ? $("#c-text").value.trim() : "";
  const fileInput = $("#c-file");
  const file = fileInput && fileInput.files ? fileInput.files[0] : null;
  if (!text) { toast(lang === "ar" ? "اكتب الإثبات الأول" : "Write the proof first", true); return; }
  if (file && file.size > 5 * 1024 * 1024) { toast(lang === "ar" ? "الصورة أكبر من 5 ميجا" : "Image is larger than 5 MB", true); return; }
  button.disabled = true;
  try {
    let path = null;
    if (file) {
      const ext = (file.name.split(".").pop() || "jpg").toLowerCase().replace(/[^a-z0-9]/g, "") || "jpg";
      const name = `${state.session.user.id}/${Date.now()}-${Math.random().toString(36).slice(2, 8)}.${ext}`;
      const { error: upErr } = await sb.storage.from("proofs").upload(name, file, { contentType: file.type || "image/jpeg", upsert: false });
      if (upErr) throw upErr;
      path = name;
    }
    const { error } = await sb.from("claims").insert({
      listing_id: listingId,
      claimant_id: state.session.user.id,
      proof_text: text,
      proof_image_path: path
    });
    if (error) throw error;
    $("#modal") && $("#modal").remove();
    toast(t("claimSent"));
    renderPanel();
  } catch (error) {
    toast(mapError(error), true);
  } finally {
    button.disabled = false;
  }
}

function sheetMsg(text, tech) {
  const box = document.getElementById("lf-msg");
  if (!box) return;
  if (!text) { box.hidden = true; box.textContent = ""; return; }
  box.hidden = false;
  box.textContent = "";
  box.appendChild(document.createTextNode(text));
  if (tech) {
    const small = document.createElement("span");
    small.className = "sheet-tech";
    small.dir = "ltr";
    small.textContent = String(tech).slice(0, 300);
    box.appendChild(document.createElement("br"));
    box.appendChild(small);
  }
  try { box.scrollIntoView({ block: "nearest" }); } catch (e) {}
}

/* the technical half of a failure, small and grey under the Arabic line */
function techDetail(err) {
  if (!err) return "";
  if (typeof err === "string") return err;
  const parts = [];
  if (err.code) parts.push("code " + err.code);
  if (err.status) parts.push("http " + err.status);
  const main = err.message || err.details || err.hint || (err.error_description) || "";
  if (main) parts.push(String(main));
  if (err.hint && err.hint !== main) parts.push("hint: " + String(err.hint));
  if (!parts.length) { try { parts.push(JSON.stringify(err)); } catch (e) { parts.push(String(err)); } }
  return parts.join(" | ");
}

function lfValue(sel) {
  const node = $(sel);
  return node && typeof node.value === "string" ? node.value : "";
}

/* anything that blows up gets said on screen, never only in the console */
function showUiError(err) {
  const text = t("errUnexpected");
  const tech = techDetail(err);
  if (document.getElementById("lf-msg")) sheetMsg(text, tech);
  else toast(text + (tech ? " — " + tech : ""), true);
  try { console.error("[ehalaty]", err); } catch (e) {}
}
window.addEventListener("error", (e) => showUiError(e.error || e.message));
window.addEventListener("unhandledrejection", (e) => showUiError(e.reason));

function openListingForm(listing) {
  const isNew = !listing;
  const wrap = el("div", { class: "modal", id: "modal" });
  const minReward = Number(state.minReward || 0);
  const reward = listing ? String(listing.reward_points) : String(Math.max(10, minReward));
  wrap.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="lf-heading">
    <div class="sheet-body">
      <h2 id="lf-heading">${esc(isNew ? t("addListing") : t("editListing"))}</h2>
      <label for="lf-type">${esc(t("fieldType"))}</label>
      <select id="lf-type"${isNew ? "" : " disabled"}>
        <option value="channel"${listing && listing.type === "channel" ? " selected" : ""}>${esc(t("typeChannel"))}</option>
        <option value="group"${listing && listing.type === "group" ? " selected" : ""}>${esc(t("typeGroup"))}</option>
        <option value="bot"${listing && listing.type === "bot" ? " selected" : ""}>${esc(t("typeBot"))}</option>
      </select>
      <label for="lf-name">${esc(t("fieldTitle"))}</label>
      <input id="lf-name" maxlength="80" value="${esc(listing ? listing.title : "")}">
      <label for="lf-ref">${esc(t("fieldRef"))}</label>
      <input id="lf-ref" dir="ltr" style="text-align:left" maxlength="200" value="${esc(listing ? listing.telegram_ref : "")}" placeholder="@mychannel">
      <p class="muted" style="font-size:13px">${esc(t("fieldRefHint"))}</p>
      <label for="lf-action">${esc(t("fieldAction"))}</label>
      <input id="lf-action" maxlength="200" value="${esc(listing ? listing.required_action : "")}" placeholder="${esc(t("fieldActionHint"))}">
      ${isNew
        ? `<label for="lf-points">${esc(t("fieldReward"))}</label>
      <input id="lf-points" type="number" min="${esc(String(minReward))}" max="100000" step="1" value="${esc(reward)}">
      <p class="muted" style="font-size:13px">${esc(t("rewardHint"))}</p>
      <label for="lf-slots">${esc(t("fieldSlots"))}</label>
      <input id="lf-slots" type="number" min="1" max="1600" step="1" value="1">
      <p class="muted" style="font-size:13px">${esc(t("slotsHint"))}</p>
      <p class="muted" style="font-size:13px">${esc(t("costNote").replace("{cost}", String(state.publishCost || 0)).replace("{bal}", String((state.profile && state.profile.points) || 0)))}</p>`
        : `<p class="muted" style="font-size:13px">${esc(t("editRewardNote").replace("{n}", esc(reward)))}</p>`}
      <p id="lf-msg" class="msg err sheet-msg" role="alert" hidden></p>
    </div>
    <div class="row">
      <button class="btn ghost" data-action="modal-close">${esc(t("cancel"))}</button>
      <button class="btn primary" data-action="listing-save" data-id="${esc(listing ? listing.id : "")}">${esc(t("save"))}</button>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  syncViewport();
  wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
}

async function saveListing(id, button) {
  try {
    const payload = {
      type: lfValue("#lf-type") || "channel",
      title: lfValue("#lf-name").trim(),
      telegram_ref: lfValue("#lf-ref").trim(),
      required_action: lfValue("#lf-action").trim()
    };
    const missing = [];
    if (!payload.title) missing.push(t("fieldTitle"));
    if (!payload.telegram_ref) missing.push(t("fieldRef"));
    if (!payload.required_action) missing.push(t("fieldAction"));
    if (missing.length) {
      sheetMsg(t("fillFields"), "empty: " + missing.join(", "));
      toast(t("fillFields"), true);
      return;
    }
    if (payload.title.length < 2) { sheetMsg(t("errTitleShort"), "title length " + payload.title.length); return; }
    if (payload.telegram_ref.length < 3) { sheetMsg(t("errRefShort"), "ref length " + payload.telegram_ref.length); return; }
    if (payload.required_action.length < 2) { sheetMsg(t("errActionShort"), "action length " + payload.required_action.length); return; }

    sheetMsg("");
    if (button) button.disabled = true;

    let error;
    if (id) {
      ({ error } = await sb.rpc("update_listing", {
        p_id: id,
        p_title: payload.title,
        p_ref: payload.telegram_ref,
        p_action: payload.required_action
      }));
    } else {
      const reward = Math.min(100000, parseInt(lfValue("#lf-points") || "0", 10) || 0);
      const minReward = Number(state.minReward || 0);
      if (reward < minReward) {
        sheetMsg(t("errRewardMin").replace("{n}", String(minReward)), "reward " + reward + " < min " + minReward);
        if (button) button.disabled = false;
        return;
      }
      const slots = Math.max(1, Math.min(1600, parseInt(lfValue("#lf-slots") || "1", 10) || 1));
      const need = Number(state.publishCost || 0) + reward * slots;
      const have = Number((state.profile && state.profile.points) || 0);
      if (have < need) {
        sheetMsg(t("errNoPoints") + " (" + need + " / " + have + ")", "need " + need + " have " + have);
        if (button) button.disabled = false;
        return;
      }
      ({ error } = await sb.rpc("create_listing", {
        p_type: payload.type, p_title: payload.title, p_ref: payload.telegram_ref,
        p_action: payload.required_action, p_reward: reward, p_slots: slots
      }));
    }
    if (error) throw error;

    const modal = $("#modal");
    if (modal) modal.remove();
    try { state.profile = await loadProfile(); updateBalance(); } catch (e) {}
    toast(id ? t("listingUpdated") : t("listingSaved"));
    renderPanel();
  } catch (err) {
    const msg = mapError(err);
    sheetMsg(msg, techDetail(err));
    toast(msg, true);
  } finally {
    if (button) button.disabled = false;
  }
}

/* ---------------- actions ---------------- */
document.addEventListener("click", async (event) => {
  const btn = event.target.closest("[data-action]");
  if (!btn) return;
  const action = btn.getAttribute("data-action");
  const id = btn.getAttribute("data-id");

  if (action === "modal-close") { $("#modal") && $("#modal").remove(); return; }
  if (action === "share-site") { shareOrCopy(location.origin + "/", "إحالاتي | Ehalaty"); return; }
  if (action === "promo-home") { location.hash = ""; route(); return; }
  if (action === "promo-submit") { await submitPromo(btn); return; }
  if (action === "promo-approve") { openPromoApprove(id, btn.getAttribute("data-amount")); return; }
  if (action === "promo-approve-confirm") {
    const amountNode = $("#pa-amount");
    const amount = amountNode ? parseInt(amountNode.value, 10) : NaN;
    if (!Number.isFinite(amount) || amount < 0 || amount > 100000) {
      const box = document.getElementById("pa-msg");
      if (box) { box.hidden = false; box.textContent = t("promoBadAmount"); }
      return;
    }
    btn.disabled = true;
    const { error } = await sb.rpc("review_promo", { p_id: id, p_approve: true, p_amount: amount });
    btn.disabled = false;
    if (error) {
      const box = document.getElementById("pa-msg");
      if (box) { box.hidden = false; box.textContent = mapError(error) + " — " + techDetail(error); }
      toast(mapError(error), true);
      return;
    }
    const modal = $("#modal");
    if (modal) modal.remove();
    toast(t("promoApprovedWith").replace("{n}", String(amount)));
    renderPanel();
    return;
  }
  if (action === "promo-reject") { openPromoReject(id); return; }
  if (action === "promo-reject-confirm") {
    const reasonNode = $("#rj-reason");
    const reason = reasonNode ? reasonNode.value.trim() : "";
    btn.disabled = true;
    const { error } = await sb.rpc("review_promo", { p_id: id, p_approve: false, p_reason: reason || null, p_amount: null });
    btn.disabled = false;
    if (error) { toast(mapError(error), true); return; }
    const modal = $("#modal");
    if (modal) modal.remove();
    toast(t("promoRejected"));
    renderPanel();
    return;
  }
  if (action === "share-invite") { shareOrCopy(inviteLink(), t("inviteTitle")); return; }
  if (action === "clear-filters") { state.browse = { q: "", sort: "new", type: "all" }; paintBrowse($("#panel")); return; }
  if (action === "install") {
    if (!state.installEvent) return;
    const ev = state.installEvent;
    state.installEvent = null;
    ev.prompt();
    try { const choice = await ev.userChoice; if (choice && choice.outcome === "accepted") toast(t("installDone")); } catch (e) {}
    renderPanel();
    return;
  }
  if (action === "claim") { openClaimModal(id); return; }
  if (action === "claim-send") { await sendClaim(id, btn); return; }
  if (action === "pk-pick") { state.pkChoice = Number(btn.getAttribute("data-size")) || 100; await renderPackagesPage(); return; }
  if (action === "pk-submit") { await submitPackageOrder(btn); return; }
  if (action === "pk-copy") {
    const w = btn.getAttribute("data-wallet") || "";
    try { await navigator.clipboard.writeText(w); btn.textContent = t("pkCopied"); } catch (e) { btn.textContent = w; }
    return;
  }
  if (action === "pk-home") { location.hash = ""; return; }
  if (action === "pk-approve" || action === "pk-reject" || action === "pk-paid") {
    const status = { "pk-approve": "approved", "pk-reject": "rejected", "pk-paid": "paid" }[action];
    let reason = null;
    if (status === "rejected") {
      reason = prompt(t("promoRejectReason") || "");
      if (reason === null) return;
    }
    const { error } = await sb.rpc("set_promo_order_status", { p_id: id, p_status: status, p_reason: reason });
    if (error) { toast(mapError(error), true); return; }
    toast(status === "approved" ? t("pkApprovedMsg") : status === "paid" ? t("pkPaidMsg") : t("pkRejectedMsg"));
    renderPanel();
    return;
  }
  if (action === "listing-new") { openListingForm(null); return; }
  if (action === "go-mine") { state.tab = "mine"; renderTabs(); renderPanel(); return; }
  if (action === "listing-edit") {
    const { data } = await sb.from("listings").select("*").eq("id", id).maybeSingle();
    openListingForm(data);
    return;
  }
  if (action === "listing-save") { await saveListing(id || null, btn); return; }
  if (action === "listing-toggle") {
    const next = btn.getAttribute("data-status") === "active" ? "paused" : "active";
    const { error } = await sb.rpc("set_listing_status", { p_id: id, p_status: next });
    if (error) toast(mapError(error), true); else { toast(t("saved")); renderPanel(); }
    return;
  }
  if (action === "listing-delete") {
    if (!confirm(t("deleteConfirm"))) return;
    const { error } = await sb.rpc("delete_listing", { p_id: id });
    if (error) { toast(mapError(error), true); return; }
    state.profile = await loadProfile();
    toast(t("saved"));
    renderPanel();
    return;
  }
  if (action === "copy-invite") {
    const link = inviteLink();
    try {
      await navigator.clipboard.writeText(link);
      toast(t("inviteCopied"));
    } catch (e) {
      const box = document.getElementById("invite-link");
      if (box) { box.focus(); box.select(); }
      toast(t("inviteCopyManual"), true);
    }
    return;
  }
  if (action === "grant") {
    const input = document.getElementById("gp-" + id);
    const pts = Math.max(1, Math.min(100000, parseInt((input && input.value) || "0", 10) || 0));
    if (!pts) { toast(t("grantPh"), true); return; }
    btn.disabled = true;
    const { error } = await sb.rpc("admin_grant_points", { p_user: id, p_points: pts, p_reason: "admin top-up" });
    btn.disabled = false;
    if (error) { toast(mapError(error), true); return; }
    toast(t("grantDone"));
    state.profile = await loadProfile();
    updateBalance();
    renderPanel();
    return;
  }
  if (action === "approve" || action === "reject") {
    btn.disabled = true;
    const fn = action === "approve" ? "approve_claim" : "reject_claim";
    const { error } = await sb.rpc(fn, { p_claim: id });
    btn.disabled = false;
    if (error) { toast(mapError(error), true); return; }
    toast(action === "approve" ? t("approved") : t("rejected"));
    state.profile = await loadProfile();
    renderPanel();
    return;
  }
  if (action === "proof-view") {
    const path = btn.getAttribute("data-path");
    const { data, error } = await sb.storage.from("proofs").createSignedUrl(path, 300);
    if (error) { toast(mapError(error), true); return; }
    window.open(data.signedUrl, "_blank", "noopener");
    return;
  }
  if (action === "ban") {
    const banned = btn.getAttribute("data-banned") === "1";
    const { error } = await sb.rpc("admin_set_ban", { target_user: id, banned: !banned });
    if (error) { toast(mapError(error), true); return; }
    toast(t("banDone"));
    renderPanel();
    return;
  }
  if (action === "profile-save") {
    const name = $("#p-name").value.trim();
    const tg = $("#p-tg").value.trim().replace(/^@/, "");
    if (name.length < 2) { toast(lang === "ar" ? "الاسم قصير" : "Name is too short", true); return; }
    const { error } = await sb.from("profiles").update({ display_name: name, telegram_username: tg || null }).eq("id", state.session.user.id);
    if (error) { toast(mapError(error), true); return; }
    state.profile = await loadProfile();
    toast(t("profileSaved"));
    renderPanel();
    return;
  }
});

/* ---------------- channel owners (promotion requests) ---------------- */
function promoStatusLabel(status) {
  if (status === "pending_review") return lang === "ar" ? "مستنية المراجعة" : "Pending review";
  if (status === "approved") return lang === "ar" ? "اتقبلت" : "Approved";
  if (status === "rejected") return lang === "ar" ? "اترفضت" : "Rejected";
  return status;
}
const promoTone = (status) => (status === "approved" ? "confirmed" : status === "rejected" ? "rejected" : "pending");

async function myPromos() {
  if (!state.session) return [];
  const { data } = await sb.from("promo_requests")
    .select("id,channel_name,channel_link,post_link,status,reward_points,reject_reason,created_at")
    .order("created_at", { ascending: false }).limit(20);
  return data || [];
}

function promoRows(rows) {
  if (!rows.length) return `<p class="muted" style="font-size:13px">${esc(t("promoNone"))}</p>`;
  return rows.map((r) => `<article class="inbox-row promo-row">
      <div class="inbox-body">
        <div class="item-title">${esc(r.channel_name)}</div>
        <div class="item-meta"><a href="${esc(r.post_link)}" target="_blank" rel="noopener" dir="ltr">${esc(r.post_link)}</a></div>
        <div class="item-meta">${esc(fmtDate(r.created_at))} · ${esc(String(r.reward_points))} ${esc(t("rewardUnit"))}</div>
        ${r.status === "rejected" && r.reject_reason ? `<p class="inbox-proof">${esc(t("promoReason"))}: ${esc(r.reject_reason)}</p>` : ""}
      </div>
      <span class="tag ${esc(promoTone(r.status))}">${esc(promoStatusLabel(r.status))}</span>
    </article>`).join("");
}

function promoPageMsg(text, tech) {
  const box = document.getElementById("pr-msg");
  if (!box) return;
  if (!text) { box.hidden = true; box.textContent = ""; return; }
  box.hidden = false;
  box.textContent = "";
  box.appendChild(document.createTextNode(text));
  if (tech) {
    const small = document.createElement("span");
    small.className = "sheet-tech";
    small.dir = "ltr";
    small.textContent = String(tech).slice(0, 300);
    box.appendChild(document.createElement("br"));
    box.appendChild(small);
  }
  try { box.scrollIntoView({ block: "nearest" }); } catch (e) {}
}

async function renderPromoPage() {
  const view = document.getElementById("view-promo");
  if (!view) return;
  let rows = [];
  try { rows = await myPromos(); } catch (e) { rows = []; }
  const reward = state.promoReward == null ? 50 : state.promoReward;
  view.innerHTML = `<section class="card promo-hero">
      <h1>${esc(t("promoTitle"))}</h1>
      <p class="muted" style="margin-top:8px">${esc(t("promoSub"))}</p>
      <ol class="promo-steps">
        <li><b>1</b><span>${esc(t("promoStep1"))}</span></li>
        <li><b>2</b><span>${esc(t("promoStep2"))}</span></li>
        <li><b>3</b><span>${esc(t("promoStep3"))}</span></li>
      </ol>
      <p class="promo-reward">${esc(t("promoRewardLine").replace("{n}", String(reward)))}</p>
    </section>
    <section class="card" style="margin-top:12px">
      <h2 class="section-title">${esc(t("promoFormTitle"))}</h2>
      <label for="pr-channel">${esc(t("promoChannel"))}</label>
      <input id="pr-channel" maxlength="80" placeholder="@mychannel">
      <label for="pr-channel-link">${esc(t("promoChannelLink"))}</label>
      <input id="pr-channel-link" dir="ltr" style="text-align:left" maxlength="200" placeholder="https://t.me/mychannel">
      <label for="pr-post">${esc(t("promoPostLink"))}</label>
      <input id="pr-post" dir="ltr" style="text-align:left" maxlength="300" placeholder="https://t.me/mychannel/12">
      <label for="pr-note">${esc(t("promoNote"))}</label>
      <input id="pr-note" maxlength="500" placeholder="${esc(t("promoNotePh"))}">
      <p id="pr-msg" class="msg err sheet-msg" role="alert" hidden></p>
      <button class="btn primary block" data-action="promo-submit" style="margin-top:12px">${esc(t("promoSubmit"))}</button>
      ${state.session ? "" : `<p class="muted" style="margin-top:10px;font-size:13px">${esc(t("promoNeedAccount"))}</p>`}
    </section>
    ${state.session ? `<section class="card" style="margin-top:12px">
      <h3 style="font-size:16px;font-weight:700">${esc(t("promoMine"))}</h3>
      <div style="margin-top:10px">${promoRows(rows)}</div>
    </section>` : ""}
    <p style="margin-top:16px;text-align:center"><a class="btn ghost sm" href="#" data-action="promo-home">${esc(t("promoBack"))}</a></p>`;
}

async function submitPromo(button) {
  if (!state.session) { promoPageMsg(t("promoNeedAccount")); return; }
  const val = (id) => { const n = document.getElementById(id); return n && typeof n.value === "string" ? n.value : ""; };
  const channel = val("pr-channel").trim();
  const channelLink = val("pr-channel-link").trim();
  const postLink = val("pr-post").trim();
  const note = val("pr-note").trim();
  const missing = [];
  if (!channel) missing.push(t("promoChannel"));
  if (!channelLink) missing.push(t("promoChannelLink"));
  if (!postLink) missing.push(t("promoPostLink"));
  if (missing.length) { promoPageMsg(t("fillFields"), "empty: " + missing.join(", ")); return; }
  promoPageMsg("");
  if (button) button.disabled = true;
  try {
    const { error } = await sb.rpc("submit_promo", {
      p_channel_name: channel, p_channel_link: channelLink, p_post_link: postLink, p_note: note || null
    });
    if (error) throw error;
    toast(t("promoSent"));
    await renderPromoPage();
  } catch (err) {
    const msg = mapError(err);
    promoPageMsg(msg, techDetail(err));
    toast(msg, true);
  } finally {
    if (button) button.disabled = false;
  }
}

async function myPromoOrders() {
  const { data, error } = await sb.from("promo_orders")
    .select("id,channel_name,channel_link,package_size,price_usd,status,reject_reason,created_at")
    .order("created_at", { ascending: false }).limit(50);
  if (error) throw error;
  return data || [];
}

function pkStatusLabel(status) {
  return t({ pending: "pkPending", approved: "pkApproved", paid: "pkPaid", rejected: "pkRejected" }[status] || "pkPending");
}

async function loadPromoPayInfo() {
  try {
    const { data } = await sb.rpc("promo_payment_info");
    state.promoPay = data || null;
    state.promoPayNote = (data && data.note) || "";
  } catch (e) { state.promoPay = null; state.promoPayNote = ""; }
}

async function loadPromoPrices() {
  if (state.promoPrices && state.promoPrices[100] != null) return;
  try {
    const { data } = await sb.rpc("promo_package_prices");
    if (data) {
      const out = {};
      for (const k of Object.keys(data)) out[Number(k)] = data[k] == null ? null : Number(data[k]);
      state.promoPrices = out;
    }
  } catch (e) { /* keep what we have */ }
}

async function myPackageUpdates() {
  try {
    const { data, error } = await sb.rpc("promo_my_updates");
    if (error) throw error;
    return Array.isArray(data) ? data : [];
  } catch (e) {
    return [];
  }
}

function pkUpdatesBanner(updates) {
  const line = (u) => {
    const reason = u.status === "rejected" && u.reject_reason ? ` · ${u.reject_reason}` : "";
    return `<li><b>${esc(u.channel_name)}</b> · ${esc(pkStatusLabel(u.status))}${esc(reason)}</li>`;
  };
  return `<section class="card pk-updates" role="status" aria-label="${esc(t("pkUpdatesAria"))}">
      <p class="pk-updates-title">${esc(t("pkUpdatesTitle").replace("{n}", String(updates.length)))}</p>
      <ul class="pk-updates-list">${updates.map(line).join("")}</ul>
      <p class="muted" style="font-size:13px;margin-top:6px">${esc(t("pkUpdatesSub"))}</p>
    </section>`;
}

async function renderPackagesPage() {
  const view = document.getElementById("view-packages");
  if (!view) return;
  await loadPromoPrices();
  if (!state.promoPay) await loadPromoPayInfo();
  const prices = state.promoPrices || {};
  const sizes = [100, 500, 1000];
  const chosen = state.pkChoice || 100;
  let rows = [];
  if (state.session) { try { rows = await myPromoOrders(); } catch (e) { rows = []; } }
  const updates = state.session ? await myPackageUpdates() : [];
  const payNote = state.promoPayNote || "";
  const card = (size) => {
    const price = prices[size];
    const on = chosen === size;
    return `<button type="button" class="pkg-card${on ? " on" : ""}" data-action="pk-pick" data-size="${size}" aria-pressed="${on ? "true" : "false"}">
      <span class="pkg-size">${esc(t("pkMembers").replace("{n}", String(size)))}</span>
      <span class="pkg-price">${price == null ? "—" : esc(t("pkPrice").replace("{n}", String(price)))}</span>
    </button>`;
  };
  const payBlock = () => {
    const pay = state.promoPay || {};
    const net = pay.network || "";
    if (!net && !pay.wallet) return `<p class="pkg-pay"><b>${esc(t("pkPayNote"))}:</b> ${esc(payNote)}</p>`;
    return `<div class="pkg-pay">
        <p class="pkg-warn">⚠️ ${esc(t("pkPayWarn").replace("{net}", net || "BEP20"))}</p>
        <p><b>${esc(t("pkPayNetwork"))}:</b> ${esc(net)}</p>
        ${pay.wallet ? `<p><b>${esc(t("pkPayWallet"))}:</b> <code dir="ltr" class="pkg-wallet">${esc(pay.wallet)}</code> <button type="button" class="btn ghost sm" data-action="pk-copy" data-wallet="${esc(pay.wallet)}">${esc(t("pkCopy"))}</button></p>` : ""}
        ${payNote ? `<p class="muted" style="font-size:13px;margin-top:6px">${esc(payNote)}</p>` : ""}
      </div>`;
  };
  const row = (r) => `<div class="pkg-order">
      <div class="pkg-order-top"><b>${esc(r.channel_name)}</b><span class="pkg-badge s-${esc(r.status)}">${esc(pkStatusLabel(r.status))}</span></div>
      <p class="muted" style="font-size:13px;margin-top:4px">${esc(t("pkMembers").replace("{n}", String(r.package_size)))} · ${esc(t("pkPrice").replace("{n}", String(r.price_usd)))}</p>
      ${r.status === "approved" ? payBlock() : ""}
      ${r.status === "rejected" && r.reject_reason ? `<p class="muted" style="font-size:13px;margin-top:4px">${esc(r.reject_reason)}</p>` : ""}
    </div>`;
  view.innerHTML = `<section class="card promo-hero">
      <h1>${esc(t("pkTitle"))}</h1>
      <p class="muted" style="margin-top:8px">${esc(t("pkSub"))}</p>
      <div class="pkg-grid">${sizes.map(card).join("")}</div>
    </section>
    ${updates.length ? pkUpdatesBanner(updates) : ""}
    <section class="card" style="margin-top:12px">
      <h2 class="section-title">${esc(t("pkOrder"))}</h2>
      <label for="pk-channel">${esc(t("pkChannelName"))}</label>
      <input id="pk-channel" maxlength="80" placeholder="@mychannel">
      <label for="pk-link">${esc(t("pkChannelLink"))}</label>
      <input id="pk-link" dir="ltr" style="text-align:left" maxlength="200" placeholder="https://t.me/mychannel">
      <label for="pk-contact">${esc(t("pkContact"))}</label>
      <input id="pk-contact" maxlength="120" placeholder="${esc(t("pkContactPh"))}">
      <p id="pk-msg" class="msg err sheet-msg" role="alert" hidden></p>
      <button class="btn primary block" data-action="pk-submit" style="margin-top:12px">${esc(t("pkSend"))}</button>
      ${state.session ? "" : `<p class="muted" style="margin-top:10px;font-size:13px">${esc(t("pkNeedAccount"))}</p>`}
    </section>
    ${state.session ? `<section class="card" style="margin-top:12px">
      <h3 style="font-size:16px;font-weight:700">${esc(t("pkMine"))}</h3>
      <div style="margin-top:10px">${rows.length ? rows.map(row).join("") : `<p class="muted" style="font-size:13px">${esc(t("pkNone"))}</p>`}</div>
    </section>` : ""}
    <p style="margin-top:16px;text-align:center"><a class="btn ghost sm" href="#" data-action="pk-home">${esc(t("pkBack"))}</a></p>`;
  if (updates.length) {
    try { await sb.rpc("promo_mark_seen", { p_ids: updates.map((u) => u.id) }); } catch (e) { /* the banner simply shows again */ }
  }
}

function pkMsg(text) {
  const node = document.getElementById("pk-msg");
  if (!node) return;
  node.textContent = text || "";
  node.hidden = !text;
}

async function submitPackageOrder(button) {
  if (!state.session) { pkMsg(t("pkNeedAccount")); return; }
  const val = (id) => { const n = document.getElementById(id); return n && typeof n.value === "string" ? n.value : ""; };
  const channel = val("pk-channel").trim();
  const link = val("pk-link").trim();
  const contact = val("pk-contact").trim();
  const size = Number(state.pkChoice || 100);
  if (![100, 500, 1000].includes(size)) { pkMsg(t("pkErrPackage")); return; }
  if (!channel || !link) { pkMsg(t("fillFields")); return; }
  pkMsg("");
  if (button) button.disabled = true;
  try {
    const { error } = await sb.rpc("create_promo_order", {
      p_channel_name: channel, p_channel_link: link, p_package: size, p_contact: contact || null
    });
    if (error) throw error;
    toast(t("pkSent"));
    await renderPackagesPage();
  } catch (err) {
    const msg = mapError(err);
    pkMsg(msg);
    toast(msg, true);
  } finally {
    if (button) button.disabled = false;
  }
}

async function renderPromoAdmin(panel) {
  const { data, error } = await sb.from("promo_requests")
    .select("id,user_id,channel_name,channel_link,post_link,note,status,reward_points,reject_reason,created_at,profiles!promo_requests_user_id_fkey(display_name)")
    .order("created_at", { ascending: false }).limit(100);
  if (error) throw error;
  const rows = data || [];
  const pending = rows.filter((r) => r.status === "pending_review");
  const rest = rows.filter((r) => r.status !== "pending_review");
  const row = (r) => {
    const who = (r.profiles && r.profiles.display_name) || "";
    return `<article class="inbox-row promo-row">
      <div class="inbox-body">
        <div class="item-title">${esc(r.channel_name)}${who ? ` · <span class="muted">${esc(who)}</span>` : ""}</div>
        <div class="item-meta"><a href="${esc(r.channel_link)}" target="_blank" rel="noopener" dir="ltr">${esc(r.channel_link)}</a></div>
        <div class="item-meta"><a href="${esc(r.post_link)}" target="_blank" rel="noopener" dir="ltr">${esc(r.post_link)}</a></div>
        ${r.note ? `<p class="inbox-proof">${esc(r.note)}</p>` : ""}
        ${r.reject_reason ? `<p class="inbox-proof">${esc(t("promoReason"))}: ${esc(r.reject_reason)}</p>` : ""}
        <div class="item-meta">${esc(t("promoRewardCol"))}: ${esc(String(r.reward_points))} ${esc(t("rewardUnit"))}</div>
        <div class="inbox-actions">
          ${r.status === "pending_review"
            ? `<button class="btn primary sm" data-action="promo-approve" data-id="${esc(r.id)}" data-amount="${esc(String(r.reward_points))}">${esc(t("approve"))}</button>
               <button class="btn danger sm" data-action="promo-reject" data-id="${esc(r.id)}">${esc(t("reject"))}</button>`
            : ""}
        </div>
      </div>
      <span class="tag ${esc(promoTone(r.status))}">${esc(promoStatusLabel(r.status))}</span>
    </article>`;
  };
  panel.innerHTML = `<h2 class="section-title">${esc(t("promoAdminTitle"))}</h2>
    <p class="section-sub">${esc(t("promoAdminSub"))}</p>
    ${pending.length ? `<div class="inbox">${pending.map(row).join("")}</div>` : `<div class="empty"><b>${esc(t("promoAdminEmpty"))}</b></div>`}
    ${rest.length ? `<h3 class="section-title" style="margin-top:var(--s-3);font-size:16px">${esc(lang === "ar" ? "اتعامل معاها" : "Already handled")}</h3><div class="inbox">${rest.slice(0, 20).map(row).join("")}</div>` : ""}`;
}

function openPromoApprove(id, amount) {
  const suggested = Number(amount);
  const value = Number.isFinite(suggested) && suggested >= 0 ? suggested : (state.promoReward == null ? 50 : state.promoReward);
  const wrap = el("div", { class: "modal", id: "modal" });
  wrap.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="pa-heading">
    <div class="sheet-body">
      <h2 id="pa-heading">${esc(t("promoApproveTitle"))}</h2>
      <label for="pa-amount">${esc(t("promoAmount"))}</label>
      <input id="pa-amount" type="number" min="0" max="100000" step="1" value="${esc(String(value))}">
      <p class="muted" style="font-size:13px">${esc(t("promoAmountHint").replace("{n}", String(state.promoReward == null ? 50 : state.promoReward)))}</p>
      <p id="pa-warn" class="msg warn-line" role="status" hidden></p>
      <p id="pa-msg" class="msg err sheet-msg" role="alert" hidden></p>
    </div>
    <div class="row">
      <button class="btn ghost" data-action="modal-close">${esc(t("cancel"))}</button>
      <button class="btn primary" data-action="promo-approve-confirm" data-id="${esc(id)}">${esc(t("approve"))}</button>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  syncViewport();
  wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
  const floor = state.promoReward == null ? 50 : state.promoReward;
  const amountInput = document.getElementById("pa-amount");
  const warn = document.getElementById("pa-warn");
  const syncWarn = () => {
    if (!amountInput || !warn) return;
    const now = parseInt(amountInput.value, 10);
    const below = Number.isFinite(now) && now < floor;
    warn.hidden = !below;
    if (below) warn.textContent = t("promoFloorWarn").replace(/\{n\}/g, String(floor));
  };
  if (amountInput) amountInput.addEventListener("input", syncWarn);
  syncWarn();
}

function openPromoReject(id) {
  const wrap = el("div", { class: "modal", id: "modal" });
  wrap.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="rj-heading">
    <div class="sheet-body">
      <h2 id="rj-heading">${esc(t("promoRejectTitle"))}</h2>
      <label for="rj-reason">${esc(t("promoRejectReason"))}</label>
      <textarea id="rj-reason" maxlength="300" rows="3"></textarea>
      <p id="rj-msg" class="msg err sheet-msg" role="alert" hidden></p>
    </div>
    <div class="row">
      <button class="btn ghost" data-action="modal-close">${esc(t("cancel"))}</button>
      <button class="btn danger" data-action="promo-reject-confirm" data-id="${esc(id)}">${esc(t("reject"))}</button>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  syncViewport();
  wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
}

function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const isPromo = hash === "promo";
  const isPackages = hash === "packages";
  const pkgView = document.getElementById("view-packages");
  if (isPackages) {
    const a = document.getElementById("view-auth"), b = document.getElementById("view-app");
    if (a) a.hidden = true;
    if (b) b.hidden = true;
    if (document.getElementById("view-promo")) document.getElementById("view-promo").hidden = true;
    if (pkgView) { pkgView.hidden = false; renderPackagesPage(); }
    return;
  }
  if (pkgView) pkgView.hidden = true;
  const authView = document.getElementById("view-auth");
  const appView = document.getElementById("view-app");
  const promoView = document.getElementById("view-promo");
  if (isPromo) {
    if (authView) authView.hidden = true;
    if (appView) appView.hidden = true;
    if (promoView) { promoView.hidden = false; renderPromoPage(); }
    return;
  }
  if (promoView) promoView.hidden = true;
  const signedIn = !!state.session;
  if (authView) authView.hidden = signedIn;
  if (appView) appView.hidden = !signedIn;
}
window.addEventListener("hashchange", route);

/* ---------------- boot ---------------- */
function showAuth() {
  const pendingEmail = (() => { try { return localStorage.getItem("ecx.pending"); } catch (e) { return null; } })();
  if (pendingEmail && $("#auth-resend")) showResend(pendingEmail);
  const refLine = $("#auth-ref");
  if (refLine) {
    if (state.refCode) {
      refLine.hidden = false;
      refLine.textContent = t("invitedByFriend").replace("{code}", state.refCode);
    } else {
      refLine.hidden = true;
    }
  }
  $("#view-auth").hidden = false;
  $("#view-app").hidden = true;
  $("#signout").hidden = true;
  route();
}

async function showApp() {
  $("#view-auth").hidden = true;
  $("#view-app").hidden = false;
  $("#signout").hidden = false;
  route();
  renderTabs();
  $("#panel").innerHTML = skeletonCards(3);
  state.profile = await loadProfile();
  state.isAdmin = await loadAdmin();
  const { data: myRows } = await sb.from("listings").select("id,status").eq("owner_id", state.session.user.id);
  state.hasListing = (myRows || []).length > 0;
  state.myActiveCount = (myRows || []).filter((r) => r.status === "active").length;
  if (state.publishCost == null) {
    const [c, s2] = await Promise.all([
      sb.rpc("setting", { p_key: "publish_cost" }),
      sb.rpc("setting", { p_key: "starter_points" })
    ]);
    state.publishCost = c.data == null ? 0 : Number(c.data);
    state.starterPoints = s2.data == null ? 0 : Number(s2.data);
    const [rb, rc] = await Promise.all([
      sb.rpc("setting", { p_key: "referral_bonus" }),
      sb.rpc("setting", { p_key: "referral_cap" })
    ]);
    state.referralBonus = rb.data == null ? 0 : Number(rb.data);
    state.referralCap = rc.data == null ? 0 : Number(rc.data);
    const ml = await sb.rpc("setting", { p_key: "max_listings_per_member" });
    state.maxListings = ml.data == null ? 5 : Number(ml.data);
    const mr = await sb.rpc("setting", { p_key: "min_reward" });
    state.minReward = mr.data == null ? 0 : Number(mr.data);
    const pr2 = await sb.rpc("setting", { p_key: "promo_reward" });
    state.promoReward = pr2.data == null ? 50 : Number(pr2.data);
    const prices = {};
    for (const size of [100, 500, 1000]) {
      const r = await sb.rpc("setting", { p_key: "promo_price_" + size });
      prices[size] = r.data == null ? null : Number(r.data);
    }
    state.promoPrices = prices;
    await loadPromoPayInfo();
  }
  if (state.profile && state.profile.is_banned) {
    state.banned = true;
    await sb.auth.signOut();
    showAuth();
    authMsg(t("errBanned"), "err");
    return;
  }
  updateBalance();
  renderTabs();
  renderPanel();
}

function readHashAuth() {
  const raw = (location.hash || "").replace(/^#/, "");
  if (!raw) return null;
  const p = new URLSearchParams(raw);
  const err = p.get("error_description") || p.get("error");
  const token = p.get("access_token");
  if (!err && !token) return null;
  return { error: err, token: token };
}

async function logVisit() {
  try {
    const key = "sb_publishable_42Em3hb5EXIFT3wBV0begw_uD121G6R";
    const { data } = await sb.auth.getSession();
    const token = data && data.session ? data.session.access_token : key;
    await fetch("https://stblxvucvidmbdmqhcnj.supabase.co/rest/v1/rpc/track_visit", {
      method: "POST",
      headers: { apikey: key, Authorization: "Bearer " + token, "Content-Type": "application/json" },
      body: JSON.stringify({ p_path: location.pathname })
    });
  } catch (e) {}
}

async function boot() {
  applyLang(lang);

  const hashAuth = readHashAuth();
  if (hashAuth && hashAuth.token) {
    authMsg(t("confirming"));
  } else if (hashAuth && hashAuth.error) {
    authMsg(t("confirmFailed"), "err");
    history.replaceState(null, "", location.pathname + location.search);
  }
  const { data } = await sb.auth.getSession();
  state.session = data.session;
  logVisit();
  if (state.session) await showApp(); else showAuth();

  route();
  sb.auth.onAuthStateChange(async (event, session) => {
    const had = !!state.session;
    state.session = session;
    if (session && !had) {
      await showApp();
      if (hashAuth && hashAuth.token) {
        history.replaceState(null, "", location.pathname + location.search);
        try { localStorage.removeItem("ecx.pending"); } catch (e) {}
        toast(t("confirmedWelcome"));
      }
    }
    if (!session && had) { showAuth(); }
  });
}

boot();
