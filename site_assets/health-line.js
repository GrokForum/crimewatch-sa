/* Watch-site data-refresh health line.
 * Reads data-refreshed (ISO 8601 with offset) and data-cadence from .health-line.
 * Marks the line stale when now is past the next expected refresh window.
 * No network, no cookies, no third-party calls. Africa/Johannesburg is UTC+2 with no DST.
 */
(function (root) {
  "use strict";

  var SAST_MS = 2 * 60 * 60 * 1000;
  var DAY_MS = 24 * 60 * 60 * 1000;

  function parseISO(value) {
    if (!value) return null;
    var date = new Date(value);
    return isNaN(date.getTime()) ? null : date;
  }

  function sastParts(date) {
    var shifted = new Date(date.getTime() + SAST_MS);
    return {
      year: shifted.getUTCFullYear(),
      month: shifted.getUTCMonth(),
      day: shifted.getUTCDate(),
      hour: shifted.getUTCHours(),
      minute: shifted.getUTCMinutes(),
      weekday: shifted.getUTCDay()
    };
  }

  function fromSast(year, month, day, hour, minute) {
    return new Date(Date.UTC(year, month, day, hour, minute, 0) - SAST_MS);
  }

  function nextWeekdayParts(year, month, day) {
    var cursor = fromSast(year, month, day, 12, 0);
    cursor = new Date(cursor.getTime() + DAY_MS);
    var parts = sastParts(cursor);
    while (parts.weekday === 0 || parts.weekday === 6) {
      cursor = new Date(cursor.getTime() + DAY_MS);
      parts = sastParts(cursor);
    }
    return parts;
  }

  function deadline(refreshed, cadence, dueHour, graceHours) {
    if (!refreshed) return null;
    var graceMs = graceHours * 60 * 60 * 1000;
    if (cadence === "nightly") {
      return new Date(refreshed.getTime() + DAY_MS + graceMs);
    }
    if (cadence === "weekday-daily") {
      var parts = sastParts(refreshed);
      var next = nextWeekdayParts(parts.year, parts.month, parts.day);
      return new Date(fromSast(next.year, next.month, next.day, dueHour, 0).getTime() + graceMs);
    }
    return null;
  }

  function isStale(refreshed, cadence, dueHour, graceHours, now) {
    var until = deadline(refreshed, cadence, dueHour, graceHours);
    if (!until) return false;
    return now.getTime() >= until.getTime();
  }

  function enhance(el, now) {
    var refreshed = parseISO(el.getAttribute("data-refreshed"));
    if (!refreshed) return;
    var cadence = el.getAttribute("data-cadence") || "";
    var dueHour = parseInt(el.getAttribute("data-due-hour") || "18", 10);
    var graceHours = parseInt(el.getAttribute("data-grace-hours") || "0", 10);
    if (isNaN(dueHour)) dueHour = 18;
    if (isNaN(graceHours)) graceHours = 0;
    el.classList.remove("health-line--stale", "health-line--ok");
    if (isStale(refreshed, cadence, dueHour, graceHours, now)) {
      el.classList.add("health-line--stale");
    } else if (cadence === "nightly" || cadence === "weekday-daily") {
      el.classList.add("health-line--ok");
    }
  }

  function run(now) {
    var current = now || new Date();
    var nodes = (root.document && root.document.querySelectorAll)
      ? root.document.querySelectorAll(".health-line[data-refreshed]")
      : [];
    for (var i = 0; i < nodes.length; i += 1) {
      enhance(nodes[i], current);
    }
  }

  var api = {
    parseISO: parseISO,
    sastParts: sastParts,
    fromSast: fromSast,
    deadline: deadline,
    isStale: isStale,
    enhance: enhance,
    run: run
  };

  root.WatchHealthLine = api;
  if (root.document) {
    if (root.document.readyState === "loading") {
      root.document.addEventListener("DOMContentLoaded", function () { run(); });
    } else {
      run();
    }
  }
})(typeof window !== "undefined" ? window : typeof globalThis !== "undefined" ? globalThis : this);
