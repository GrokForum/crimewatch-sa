/* CrimeWatch SA category and quarterly trends. No network requests: data comes from trends-data.js. */
(function () {
  "use strict";
  var D = window.CW_TRENDS;
  var root = document.getElementById("trends-app");
  if (!D || !root) { return; }

  var viewSel = document.getElementById("trend-view");
  var catWrap = document.getElementById("trend-cat-wrap");
  var catSel = document.getElementById("trend-cat");
  var provWrap = document.getElementById("trend-prov-wrap");
  var provSel = document.getElementById("trend-prov");
  var scopeWrap = document.getElementById("trend-scope-wrap");
  var scopeSel = document.getElementById("trend-scope");
  var sortSel = document.getElementById("trend-sort");
  var filterInp = document.getElementById("trend-filter");
  var statusEl = document.getElementById("trend-status");
  var outEl = document.getElementById("trends-output");
  var tools = document.querySelector(".trend-tools");
  var fallback = document.getElementById("trends-static");

  if (tools) { tools.hidden = false; }
  if (fallback) { fallback.hidden = true; }

  var summarySet = {};
  D.summary_categories.forEach(function (c) { summarySet[c] = true; });

  function num(n) { return Number(n).toLocaleString("en-ZA"); }
  function signedNum(n) { return (n > 0 ? "+" : "") + num(n); }
  function fmtPct(p, curr, prev) {
    if (p === null || p === undefined) { return curr ? "new" : "0.0%"; }
    return (p > 0 ? "+" : "") + Number(p).toFixed(1) + "%";
  }
  function el(tag, text, cls) {
    var x = document.createElement(tag);
    if (text !== undefined && text !== null) { x.textContent = text; }
    if (cls) { x.className = cls; }
    return x;
  }
  function linkCell(text, href) {
    var a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    return a;
  }
  function buildTable(headers, rows, numericFrom) {
    var t = el("table"), th = el("thead"), tr = el("tr"), tb = el("tbody");
    headers.forEach(function (h, i) { tr.appendChild(el("th", h, i >= numericFrom ? "n" : "")); });
    th.appendChild(tr); t.appendChild(th);
    rows.forEach(function (r) {
      var row = el("tr");
      r.forEach(function (c, i) {
        var td = el("td", null, i >= numericFrom ? "n" : "");
        if (c && typeof c === "object" && c.nodeType) { td.appendChild(c); }
        else { td.textContent = String(c); }
        row.appendChild(td);
      });
      tb.appendChild(row);
    });
    t.appendChild(tb);
    return t;
  }

  // Populate category and province selectors
  D.categories.forEach(function (cat, idx) {
    var opt = el("option", cat);
    opt.value = String(idx);
    if (cat === "Murder") { opt.selected = true; }
    catSel.appendChild(opt);
  });
  Object.keys(D.provinces).sort().forEach(function (prov) {
    var opt = el("option", prov);
    opt.value = prov;
    provSel.appendChild(opt);
  });

  function sortItems(items, mode) {
    return items.slice().sort(function (a, b) {
      if (mode === "q26_desc") { return b.q26 - a.q26 || a.name.localeCompare(b.name); }
      if (mode === "q25_desc") { return b.q25 - a.q25 || a.name.localeCompare(b.name); }
      if (mode === "diff_desc") { return b.diff - a.diff || a.name.localeCompare(b.name); }
      if (mode === "diff_asc") { return a.diff - b.diff || a.name.localeCompare(b.name); }
      if (mode === "pct_desc") {
        var pa = a.pct === null ? -999999 : a.pct;
        var pb = b.pct === null ? -999999 : b.pct;
        return pb - pa || b.q26 - a.q26;
      }
      if (mode === "rate_desc") {
        var ra = a.rate === null ? -1 : a.rate;
        var rb = b.rate === null ? -1 : b.rate;
        return rb - ra || b.q26 - a.q26;
      }
      return a.name.localeCompare(b.name);
    });
  }

  function render() {
    var view = viewSel.value;
    var q = filterInp.value.trim().toLowerCase();
    var sortMode = sortSel.value;

    catWrap.hidden = (view === "national");
    scopeWrap.hidden = (view !== "national");
    provWrap.hidden = (view !== "district");

    outEl.textContent = "";
    var p0 = D.periods[0].label;
    var p1 = D.periods[1].label;

    if (view === "national") {
      var scope = scopeSel.value;
      var items = D.categories.map(function (cat, idx) {
        var v = D.national[idx];
        return { name: cat, q25: v[0], q26: v[1], diff: v[2], pct: v[3], rate: v[4] };
      }).filter(function (it) {
        if (scope === "summary" && !summarySet[it.name]) { return false; }
        if (q && it.name.toLowerCase().indexOf(q) < 0) { return false; }
        return true;
      });
      items = sortItems(items, sortMode);
      statusEl.textContent = "Showing " + items.length + " of " + D.categories.length + " official SAPS categories (South Africa, " + p0 + " vs " + p1 + ").";
      var rows = items.map(function (it) {
        return [it.name, num(it.q25), num(it.q26), signedNum(it.diff), fmtPct(it.pct, it.q26, it.q25), it.rate.toFixed(1)];
      });
      outEl.appendChild(buildTable(["Crime category", p0, p1, "Count change", "% change", "Per 100,000 (derived)"], rows, 1));
      outEl.appendChild(el("p", "Derived national rate uses the sum of the nine SAPS provincial population figures (" + num(D.national_population) + ", SAPS 2021 series).", "note"));
      return;
    }

    var catIdx = Number(catSel.value) || 0;
    var catName = D.categories[catIdx];

    if (view === "province") {
      var pItems = Object.keys(D.provinces).map(function (prov) {
        var rec = D.provinces[prov];
        var v = rec.values[catIdx];
        return { name: prov, pop: rec.population, q25: v[0], q26: v[1], diff: v[2], pct: v[3], rate: v[4] };
      }).filter(function (it) {
        return !q || it.name.toLowerCase().indexOf(q) >= 0;
      });
      pItems = sortItems(pItems, sortMode);
      statusEl.textContent = catName + " across " + pItems.length + " provinces (" + p0 + " vs " + p1 + ").";
      var pRows = pItems.map(function (it) {
        return [it.name, num(it.q25), num(it.q26), signedNum(it.diff), fmtPct(it.pct, it.q26, it.q25), it.rate.toFixed(1), num(it.pop)];
      });
      outEl.appendChild(buildTable(["Province", p0, p1, "Count change", "% change", "Per 100,000 (derived)", "Population (SAPS)"], pRows, 1));
      return;
    }

    // District view
    var provFilter = provSel.value;
    var dItems = D.districts.map(function (rec) {
      var pair = rec.v[catIdx];
      var q25 = pair[0], q26 = pair[1], diff = q26 - q25;
      var pct = q25 === 0 ? null : Math.round((diff / q25) * 1000) / 10;
      return { key: rec.k, name: rec.d, province: rec.p, q25: q25, q26: q26, diff: diff, pct: pct, rate: null };
    }).filter(function (it) {
      if (provFilter && it.province !== provFilter) { return false; }
      if (q && it.name.toLowerCase().indexOf(q) < 0 && it.province.toLowerCase().indexOf(q) < 0 && it.key.indexOf(q) < 0) { return false; }
      return true;
    });
    dItems = sortItems(dItems, sortMode === "rate_desc" ? "q26_desc" : sortMode);
    statusEl.textContent = catName + " across " + dItems.length + " police districts (" + p0 + " vs " + p1 + "). No official district population denominator is published in this release, so counts and changes are shown.";
    var dRows = dItems.map(function (it) {
      var dLink = linkCell(it.name, "/stations/?district=" + encodeURIComponent(it.key));
      return [dLink, it.province, num(it.q25), num(it.q26), signedNum(it.diff), fmtPct(it.pct, it.q26, it.q25)];
    });
    outEl.appendChild(buildTable(["Police district", "Province", p0, p1, "Count change", "% change"], dRows, 2));
  }

  [viewSel, catSel, provSel, scopeSel, sortSel].forEach(function (ctrl) {
    ctrl.addEventListener("change", render);
  });
  filterInp.addEventListener("input", render);
  render();
}());
