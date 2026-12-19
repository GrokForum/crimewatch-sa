/* CrimeWatch SA police-station and district profiles. No network requests: data comes from stations-data.js. */
(function () {
  "use strict";
  var D = window.CW_STATIONS;
  var app = document.getElementById("stations-app");
  if (!D || !app) { return; }

  var fallback = document.getElementById("stations-static");
  if (fallback) { fallback.hidden = true; }

  var stationByKey = {};
  D.stations.forEach(function (s) { stationByKey[s.k] = s; });
  var districtByKey = {};
  D.districts.forEach(function (d) { districtByKey[d.k] = d; });
  var provStationCounts = {};
  D.stations.forEach(function (s) { provStationCounts[s.p] = (provStationCounts[s.p] || 0) + 1; });
  var provDistrictCounts = {};
  D.districts.forEach(function (d) { provDistrictCounts[d.p] = (provDistrictCounts[d.p] || 0) + 1; });
  var availLayers = D.layers.filter(function (l) { return l.available; });
  var unavailLayers = D.layers.filter(function (l) { return !l.available; });
  var provinces = Object.keys(provStationCounts).sort();

  var state = {
    mode: "stations",
    province: "",
    layer: "murder",
    query: ""
  };

  function num(n) { return Number(n).toLocaleString("en-ZA"); }
  function signedNum(n) { return (n > 0 ? "+" : "") + num(n); }
  function pctText(curr, prev) {
    if (!prev) { return curr ? "new" : "0.0%"; }
    var p = (curr - prev) / prev * 100;
    return (p > 0 ? "+" : "") + p.toFixed(1) + "%";
  }
  function el(tag, text, cls) {
    var x = document.createElement(tag);
    if (text !== undefined && text !== null) { x.textContent = text; }
    if (cls) { x.className = cls; }
    return x;
  }
  function navLink(text, href, onClick) {
    var a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    if (onClick) {
      a.addEventListener("click", function (evt) {
        if (!evt.metaKey && !evt.ctrlKey && !evt.shiftKey && !evt.altKey && evt.button === 0) {
          evt.preventDefault();
          onClick();
        }
      });
    }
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

  function pushUrl(search) {
    var next = "/stations/" + (search || "");
    if (window.location.pathname + window.location.search !== next && window.history && window.history.pushState) {
      window.history.pushState(null, "", next);
    }
    renderRoute();
  }

  function renderUnavailableNote() {
    var names = unavailLayers.map(function (l) { return l.label; }).join(", ");
    return el("p", names + ": " + D.noData + " in this release (shown blank, not as zero). See the high-profile page for official provincial or national figures.", "note");
  }

  function renderSourceNote() {
    var p = el("p", "Counts are crimes recorded by SAPS (charges counted, not court findings). Official source: ", "note");
    var a = document.createElement("a");
    a.href = D.source;
    a.rel = "noopener noreferrer";
    a.textContent = "SAPS Q2 2026/27 workbook (RAW Data sheet)";
    p.appendChild(a);
    p.appendChild(document.createTextNode("."));
    return p;
  }

  function renderStationProfile(st) {
    app.textContent = "";
    var bc = el("p", null, "breadcrumb");
    bc.appendChild(navLink("All stations & districts", "/stations/", function () { pushUrl(""); }));
    bc.appendChild(document.createTextNode(" / "));
    bc.appendChild(navLink(st.d, "/stations/?district=" + encodeURIComponent(st.dk), function () {
      pushUrl("?district=" + encodeURIComponent(st.dk));
    }));
    bc.appendChild(document.createTextNode(" / " + st.s));
    app.appendChild(bc);

    var card = el("section", null, "profile-card");
    var h2 = el("h2", st.s + " Police Station");
    card.appendChild(h2);

    var meta = el("p", null, "profile-meta");
    meta.appendChild(el("code", st.k, "key-badge"));
    meta.appendChild(document.createTextNode(" · " + st.p + " · "));
    meta.appendChild(navLink(st.d, "/stations/?district=" + encodeURIComponent(st.dk), function () {
      pushUrl("?district=" + encodeURIComponent(st.dk));
    }));
    meta.appendChild(document.createTextNode(" · "));
    var lab = el("span", "Proven", "label label-proven");
    lab.setAttribute("data-label", "Proven");
    meta.appendChild(lab);
    card.appendChild(meta);

    var distRec = districtByKey[st.dk];
    var distCount = distRec ? distRec.sc : 0;
    var provCount = provStationCounts[st.p] || 0;
    var p0 = D.periods[0].label;
    var p1 = D.periods[1].label;

    var rows = availLayers.map(function (lay) {
      var pair = st.v[lay.key];
      var rk = st.r[lay.key];
      var q26 = pair[0], q25 = pair[1];
      return [
        lay.label,
        num(q26),
        num(q25),
        signedNum(q26 - q25),
        pctText(q26, q25),
        "#" + rk[0] + " / " + num(D.stations.length),
        "#" + rk[1] + " / " + num(provCount),
        "#" + rk[2] + " / " + num(distCount)
      ];
    });
    card.appendChild(buildTable(
      ["Crime layer", p1, p0, "Change", "% change", "National rank", "Province rank", "District rank"],
      rows,
      1
    ));
    card.appendChild(el("p", "Ranks are ordered highest-to-lowest recorded count in " + p1 + " (ties share the higher rank). No official station-precinct population denominator is published in this release.", "note"));
    card.appendChild(renderUnavailableNote());
    card.appendChild(renderSourceNote());
    app.appendChild(card);

    // Peer stations in the same police district
    var peers = D.stations.filter(function (x) { return x.dk === st.dk; })
      .sort(function (a, b) { return b.v.murder[0] - a.v.murder[0] || a.s.localeCompare(b.s); });
    app.appendChild(el("h3", "All police stations in " + st.d + " (" + peers.length + ")"));
    var peerRows = peers.map(function (x) {
      var cell = x.k === st.k ? el("strong", x.s + " (this station)") : navLink(x.s, "/stations/?station=" + encodeURIComponent(x.k), function () {
        pushUrl("?station=" + encodeURIComponent(x.k));
      });
      return [cell, num(x.v.murder[0]), num(x.v.gbv_rape[0]), num(x.v.kidnapping[0]), num(x.v.all_17_serious[0])];
    });
    app.appendChild(buildTable(["Station", "Murder", "GBV: rape", "Kidnapping", "All 17 serious"], peerRows, 1));
  }

  function renderDistrictProfile(dist) {
    app.textContent = "";
    var bc = el("p", null, "breadcrumb");
    bc.appendChild(navLink("All stations & districts", "/stations/", function () { pushUrl(""); }));
    bc.appendChild(document.createTextNode(" / " + dist.d));
    app.appendChild(bc);

    var card = el("section", null, "profile-card");
    card.appendChild(el("h2", dist.d));
    var meta = el("p", null, "profile-meta");
    meta.appendChild(el("code", dist.k, "key-badge"));
    meta.appendChild(document.createTextNode(" · " + dist.p + " · " + dist.sc + " police stations · "));
    var lab = el("span", "Proven", "label label-proven");
    lab.setAttribute("data-label", "Proven");
    meta.appendChild(lab);
    card.appendChild(meta);

    var provDCount = provDistrictCounts[dist.p] || 0;
    var p0 = D.periods[0].label;
    var p1 = D.periods[1].label;
    var disputeNotes = [];

    var rows = availLayers.map(function (lay) {
      var pair = dist.v[lay.key];
      var rk = dist.r[lay.key];
      var q26 = pair[0], q25 = pair[1];
      var disp = D.districtDisputes[dist.d + "|" + lay.key];
      if (disp) {
        disputeNotes.push(lay.label + ": official district row " + num(disp[0]) + ", station rows sum " + num(disp[1]) + ".");
      }
      return [
        lay.label,
        num(q26),
        num(q25),
        signedNum(q26 - q25),
        pctText(q26, q25),
        "#" + rk[0] + " / " + num(D.districts.length),
        "#" + rk[1] + " / " + num(provDCount)
      ];
    });
    card.appendChild(buildTable(
      ["Crime layer", p1, p0, "Change", "% change", "National rank", "Province rank"],
      rows,
      1
    ));
    if (disputeNotes.length) {
      var dp = el("p", null, "nodata");
      var dlab = el("span", "Disputed", "label label-disputed");
      dlab.setAttribute("data-label", "Disputed");
      dp.appendChild(dlab);
      dp.appendChild(document.createTextNode(" Internal SAPS workbook discrepancy in " + dist.d + ": " + disputeNotes.join(" ")));
      card.appendChild(dp);
    }
    card.appendChild(renderUnavailableNote());
    card.appendChild(renderSourceNote());
    app.appendChild(card);

    var memberStations = D.stations.filter(function (s) { return s.dk === dist.k; })
      .sort(function (a, b) { return b.v.murder[0] - a.v.murder[0] || a.s.localeCompare(b.s); });
    app.appendChild(el("h3", "Police stations in " + dist.d + " (" + memberStations.length + ")"));
    var stRows = memberStations.map(function (s) {
      return [
        navLink(s.s, "/stations/?station=" + encodeURIComponent(s.k), function () {
          pushUrl("?station=" + encodeURIComponent(s.k));
        }),
        el("code", s.k),
        num(s.v.murder[0]),
        num(s.v.gbv_sexual_offences[0]),
        num(s.v.kidnapping[0]),
        num(s.v.all_17_serious[0])
      ];
    });
    app.appendChild(buildTable(["Station", "Station key", "Murder", "GBV: sexual offences", "Kidnapping", "All 17 serious"], stRows, 2));
  }

  function renderDirectory(notFoundMsg) {
    app.textContent = "";
    if (notFoundMsg) {
      app.appendChild(el("p", notFoundMsg, "nodata"));
    }

    var controls = el("div", null, "sweep-tools");
    var modeWrap = el("div", null, "field");
    var modeLab = el("label", "Directory view"); modeLab.htmlFor = "st-mode";
    var modeSel = el("select"); modeSel.id = "st-mode";
    var o1 = el("option", "Police stations (" + num(D.stations.length) + ")"); o1.value = "stations";
    var o2 = el("option", "Police districts (" + num(D.districts.length) + ")"); o2.value = "districts";
    modeSel.appendChild(o1); modeSel.appendChild(o2); modeSel.value = state.mode;
    modeWrap.appendChild(modeLab); modeWrap.appendChild(modeSel);

    var provWrap = el("div", null, "field");
    var provLab = el("label", "Province"); provLab.htmlFor = "st-prov";
    var provSel = el("select"); provSel.id = "st-prov";
    var pall = el("option", "All provinces"); pall.value = "";
    provSel.appendChild(pall);
    provinces.forEach(function (p) { var o = el("option", p); o.value = p; provSel.appendChild(o); });
    provSel.value = state.province;
    provWrap.appendChild(provLab); provWrap.appendChild(provSel);

    var layWrap = el("div", null, "field");
    var layLab = el("label", "Sort by crime layer"); layLab.htmlFor = "st-layer";
    var laySel = el("select"); laySel.id = "st-layer";
    availLayers.forEach(function (l) { var o = el("option", l.label); o.value = l.key; laySel.appendChild(o); });
    var oAlpha = el("option", "Name (A–Z)"); oAlpha.value = "alpha";
    laySel.appendChild(oAlpha);
    laySel.value = state.layer;
    layWrap.appendChild(layLab); layWrap.appendChild(laySel);

    var qWrap = el("div", null, "field");
    var qLab = el("label", "Search name or key"); qLab.htmlFor = "st-search";
    var qInp = el("input"); qInp.type = "search"; qInp.id = "st-search"; qInp.value = state.query;
    qInp.placeholder = "e.g. Khayelitsha or wc-khayelitsha";
    qWrap.appendChild(qLab); qWrap.appendChild(qInp);

    controls.appendChild(modeWrap);
    controls.appendChild(provWrap);
    controls.appendChild(layWrap);
    controls.appendChild(qWrap);
    app.appendChild(controls);

    var status = el("p", "", "note");
    var holder = el("div");
    app.appendChild(status);
    app.appendChild(holder);

    function drawList() {
      state.mode = modeSel.value;
      state.province = provSel.value;
      state.layer = laySel.value;
      state.query = qInp.value;
      var q = state.query.trim().toLowerCase();
      var layKey = state.layer === "alpha" ? "murder" : state.layer;
      var layLabel = "Murder";
      availLayers.forEach(function (l) { if (l.key === layKey) { layLabel = l.label; } });
      holder.textContent = "";

      if (state.mode === "districts") {
        var dlist = D.districts.filter(function (d) {
          if (state.province && d.p !== state.province) { return false; }
          if (q && d.d.toLowerCase().indexOf(q) < 0 && d.p.toLowerCase().indexOf(q) < 0 && d.k.indexOf(q) < 0) { return false; }
          return true;
        }).sort(function (a, b) {
          if (state.layer === "alpha") { return a.d.localeCompare(b.d); }
          return b.v[layKey][0] - a.v[layKey][0] || a.d.localeCompare(b.d);
        });
        status.textContent = "Showing " + num(dlist.length) + " police districts. Select a district for its full profile.";
        var drows = dlist.map(function (d) {
          var v = d.v[layKey];
          return [
            navLink(d.d, "/stations/?district=" + encodeURIComponent(d.k), function () {
              pushUrl("?district=" + encodeURIComponent(d.k));
            }),
            d.p,
            num(d.sc),
            num(v[0]),
            num(v[1]),
            pctText(v[0], v[1])
          ];
        });
        holder.appendChild(buildTable(["Police district", "Province", "Stations", layLabel + " (Jul–Sep 2026)", "Jul–Sep 2025", "% change"], drows, 2));
        return;
      }

      var slist = D.stations.filter(function (s) {
        if (state.province && s.p !== state.province) { return false; }
        if (q && s.s.toLowerCase().indexOf(q) < 0 && s.d.toLowerCase().indexOf(q) < 0 && s.p.toLowerCase().indexOf(q) < 0 && s.k.indexOf(q) < 0) { return false; }
        return true;
      }).sort(function (a, b) {
        if (state.layer === "alpha") { return a.s.localeCompare(b.s); }
        return b.v[layKey][0] - a.v[layKey][0] || a.s.localeCompare(b.s);
      });
      var shown = slist.slice(0, 200);
      status.textContent = "Showing " + num(shown.length) + " of " + num(slist.length) + " matching police stations" + (slist.length > 200 ? " (refine search or province filter to narrow further)" : "") + ". Select any station or district for its full profile.";
      var srows = shown.map(function (s) {
        var v = s.v[layKey];
        return [
          navLink(s.s, "/stations/?station=" + encodeURIComponent(s.k), function () {
            pushUrl("?station=" + encodeURIComponent(s.k));
          }),
          navLink(s.d, "/stations/?district=" + encodeURIComponent(s.dk), function () {
            pushUrl("?district=" + encodeURIComponent(s.dk));
          }),
          s.p,
          num(v[0]),
          num(v[1]),
          pctText(v[0], v[1])
        ];
      });
      holder.appendChild(buildTable(["Police station", "Police district", "Province", layLabel + " (Jul–Sep 2026)", "Jul–Sep 2025", "% change"], srows, 3));
    }

    [modeSel, provSel, laySel].forEach(function (c) { c.addEventListener("change", drawList); });
    qInp.addEventListener("input", drawList);
    drawList();
  }

  function renderRoute() {
    var params = new URLSearchParams(window.location.search);
    var stKey = params.get("station");
    var distKey = params.get("district");
    if (stKey) {
      var st = stationByKey[stKey];
      if (st) { renderStationProfile(st); return; }
      renderDirectory("No police station found for key '" + stKey + "'. Search the directory below.");
      return;
    }
    if (distKey) {
      var dist = districtByKey[distKey];
      if (dist) { renderDistrictProfile(dist); return; }
      renderDirectory("No police district found for key '" + distKey + "'. Search the directory below.");
      return;
    }
    renderDirectory(null);
  }

  window.addEventListener("popstate", renderRoute);
  renderRoute();
}());
