// Compares the JS engine with the Python engine on the real synthetic data.
// Run: python3 tests/dump_python_results.py > /tmp/py.json && node tests/parity_check.js /tmp/py.json
const fs = require("fs");
const E = require("../site/assets/engine.js");
const py = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
let bad = 0;
for (const c of py.normalize) {
  const e = E.normalizeEmail(c.email);
  const a = E.normalizeAddress(c.address, c.postcode);
  const p = E.normalizePhone(c.phone);
  if (e.key !== c.emailKey || e.hadPlusTag !== c.hadPlus || a !== c.addressKey || p !== c.phoneKey) {
    if (bad++ < 10) console.log("NORMALIZE MISMATCH", c, e, a, p);
  }
}
for (const c of py.scoring) {
  const d = E.scoreFeatures(c.features);
  if (d.score !== c.score || d.action !== c.action || d.withholdDiscount !== c.withhold ||
      JSON.stringify(d.reasons) !== JSON.stringify(c.reasons)) {
    if (bad++ < 10) console.log("SCORE MISMATCH", c, d);
  }
}
console.log(`checked ${py.normalize.length} normalisations and ${py.scoring.length} scores, mismatches: ${bad}`);
process.exit(bad ? 1 : 0);
