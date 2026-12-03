/* Browser port of src/normalize.py and src/scoring.py.
   Keep the two in sync: tests/parity_check.js compares them on real data. */
(function (root) {
  "use strict";

  var BLOCK_AT = 70, REVIEW_AT = 40, HOUSEHOLD_CAP = 4;
  var YEAR_SUFFIX = /(19[4-9]\d|20[0-3]\d)$/;
  var TRAILING_DIGITS = /\d+$/;

  function normalizeEmail(email) {
    email = (email || "").trim().toLowerCase();
    if (email.indexOf("@") < 0) {
      return { key: email, exact: email, hadPlusTag: false, strippedDigits: false };
    }
    var at = email.lastIndexOf("@");
    var local = email.slice(0, at), domain = email.slice(at + 1);
    if (domain === "googlemail.com") domain = "gmail.com";
    var hadPlus = local.indexOf("+") >= 0;
    if (hadPlus) local = local.split("+")[0];
    if (domain === "gmail.com") local = local.split(".").join("");
    var exact = local + "@" + domain;
    var base = local, stripped = false;
    if (!YEAR_SUFFIX.test(local)) {
      var m = TRAILING_DIGITS.exec(local);
      if (m && m.index > 0) { base = local.slice(0, m.index); stripped = true; }
    }
    return { key: base + "@" + domain, exact: exact, hadPlusTag: hadPlus, strippedDigits: stripped };
  }

  var UNIT = /\b(apt|apartment|flat|unit|whg|wohnung)\.?\s*[\w-]*\b/g;
  var ABBREV = [["strasse", "str"], ["stra\u00dfe", "str"], ["street", "str"], ["str.", "str"], ["platz", "pl"], ["weg", "weg"]];

  function normalizeAddress(address, postcode) {
    var a = (address || "").toLowerCase();
    a = a.replace(UNIT, " ");
    ABBREV.forEach(function (p) { a = a.split(p[0]).join(p[1]); });
    a = a.replace(/[^a-z0-9 ]/g, " ");
    a = a.replace(/\s+/g, " ").trim();
    var pc = (postcode || "").replace(/\D/g, "");
    return a ? a + "|" + pc : "";
  }

  function normalizePhone(phone) {
    var d = (phone || "").replace(/\D/g, "");
    if (d.indexOf("0049") === 0) d = d.slice(4);
    else if (d.indexOf("49") === 0) d = d.slice(2);
    return d.replace(/^0+/, "");
  }

  function scoreFeatures(f) {
    var score = 0, hh = 0, reasons = [];
    if (f.emailCount) {
      if (f.emailCount >= 5) { score += 20; reasons.push("email alias of " + f.emailCount + " existing accounts"); }
      else { score += 10; reasons.push("email alias of " + f.emailCount + " existing account(s)"); }
      if (f.emailHadPlus) { score += 10; reasons.push("alias uses +tag"); }
      if (f.emailRecent24h >= 5) { score += 40; reasons.push(f.emailRecent24h + " aliases of this email created in 24h"); }
      else if (f.emailRecent24h >= 2) { score += 25; reasons.push(f.emailRecent24h + " aliases of this email created in 24h"); }
    }
    if (f.deviceCount >= HOUSEHOLD_CAP) { hh += 40; reasons.push("device already used by " + f.deviceCount + " accounts"); }
    else if (f.deviceCount >= 1) { hh += 15; reasons.push("device already used by " + f.deviceCount + " account(s)"); }

    if (f.ipRecent1h >= 20) { score += 35; reasons.push(f.ipRecent1h + " signups from this IP in the last hour"); }
    else if (f.ipRecent1h >= 5) { score += 25; reasons.push(f.ipRecent1h + " signups from this IP in the last hour"); }
    if (f.ipTotal >= 50) { score += 10; reasons.push("IP seen on " + f.ipTotal + " accounts overall"); }

    if (f.addressCount >= HOUSEHOLD_CAP + 1) { hh += 40; reasons.push("delivery address on " + f.addressCount + " accounts"); }

    if (f.phoneCount) {
      hh += f.phoneCount < HOUSEHOLD_CAP ? 15 : 35;
      reasons.push("phone number on " + f.phoneCount + " account(s)");
    }
    if (score === 0) hh = Math.min(hh, BLOCK_AT - 10);
    score = Math.min(score + hh, 100);

    var action = score >= BLOCK_AT ? "block" : (score >= REVIEW_AT ? "review" : "allow");
    var withhold = action !== "allow";
    if (f.addressDiscounts >= HOUSEHOLD_CAP) {
      withhold = true;
      reasons.push("household cap: " + HOUSEHOLD_CAP + " accounts at this address already got the discount");
    }
    return { score: score, action: action, withholdDiscount: withhold, reasons: reasons };
  }

  /* Look up counts in the demo snapshot (see src/export_site_data.py) and score. */
  function checkSignup(state, input) {
    var e = normalizeEmail(input.email);
    var addrKey = normalizeAddress(input.address, input.postcode);
    var phoneKey = normalizePhone(input.phone);
    var em = state.emails[e.key] || {};
    var ad = state.addresses[addrKey] || {};
    var ip = state.ips[(input.ip || "").trim()] || {};
    var f = {
      emailCount: em.count || 0,
      emailHadPlus: e.hadPlusTag,
      emailRecent24h: em.recent24h || 0,
      deviceCount: state.devices[(input.device || "").trim()] || 0,
      ipRecent1h: ip.recent1h || 0,
      ipTotal: ip.total || 0,
      addressCount: ad.count || 0,
      addressDiscounts: ad.discounts || 0,
      phoneCount: state.phones[phoneKey] || 0
    };
    var d = scoreFeatures(f);
    d.emailKey = e.key;
    d.features = f;
    return d;
  }

  var api = { normalizeEmail: normalizeEmail, normalizeAddress: normalizeAddress, normalizePhone: normalizePhone,
              scoreFeatures: scoreFeatures, checkSignup: checkSignup, BLOCK_AT: BLOCK_AT, REVIEW_AT: REVIEW_AT,
              HOUSEHOLD_CAP: HOUSEHOLD_CAP };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Engine = api;
})(typeof window !== "undefined" ? window : this);
