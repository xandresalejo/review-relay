/*
 * Review Relay website widget (C7 -> Carolina's website, interface I8).
 *
 * Usage on any page (for example her Netlify site):
 *   <div id="review-relay" data-feed="https://YOUR-HOST/feed.json"></div>
 *   <script src="https://YOUR-HOST/widget.js" defer></script>
 *
 * It only reads the public feed. It shows the original review text, the
 * overall Google rating, and a link to all reviews (NFR-14). If the feed
 * can't be loaded, it shows a link to her Google reviews instead.
 */
(function () {
  "use strict";
  var FALLBACK_URL = "https://www.google.com/maps/search/Afters+Photo+Booth";

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text; // textContent: never parse review text as HTML
    return e;
  }
  function stars(n) {
    return "★".repeat(n) + "☆".repeat(5 - n);
  }
  function style() {
    if (document.getElementById("rr-style")) return;
    var s = document.createElement("style");
    s.id = "rr-style";
    s.textContent =
      ".rr-wrap{font-family:inherit;max-width:900px;margin:0 auto}" +
      ".rr-head{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px}" +
      ".rr-rating{font-size:15px}.rr-stars{color:#c9932b;letter-spacing:1px}" +
      ".rr-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px;margin-top:14px}" +
      ".rr-card{background:#fff;border:1px solid #e8e2db;border-radius:10px;padding:14px;font-size:14px;line-height:1.45}" +
      ".rr-name{font-weight:600;margin-top:6px}.rr-date{color:#888;font-size:12px}" +
      ".rr-note{font-size:12px;color:#777;margin-top:12px}";
    document.head.appendChild(s);
  }
  function fallback(root, url) {
    root.innerHTML = "";
    var p = el("p");
    var a = el("a", "", "Read our reviews on Google");
    a.href = url || FALLBACK_URL;
    a.target = "_blank";
    a.rel = "noopener";
    p.appendChild(a);
    root.appendChild(p);
  }
  function render(root, feed) {
    root.innerHTML = "";
    var wrap = el("div", "rr-wrap");
    var head = el("div", "rr-head");
    head.appendChild(el("h2", "", feed.heading || "Selected reviews from Google"));
    var rating = el("div", "rr-rating");
    rating.appendChild(el("span", "rr-stars", stars(Math.round(feed.overall_rating || 0)) + " "));
    rating.appendChild(document.createTextNode(
      (feed.overall_rating || 0).toFixed(1) + " on Google (" + feed.total_google_reviews + " reviews)"));
    head.appendChild(rating);
    wrap.appendChild(head);

    var grid = el("div", "rr-grid");
    (feed.reviews || []).forEach(function (r) {
      var c = el("div", "rr-card");
      c.appendChild(el("div", "rr-stars", stars(r.rating)));
      c.appendChild(el("div", "", r.text));
      c.appendChild(el("div", "rr-name", r.reviewer_name));
      c.appendChild(el("div", "rr-date", (r.posted_at || "").slice(0, 10)));
      grid.appendChild(c);
    });
    wrap.appendChild(grid);

    var note = el("div", "rr-note", (feed.disclosure || "") + " ");
    var link = el("a", "", "See all reviews on Google");
    link.href = feed.google_listing_url || FALLBACK_URL;
    link.target = "_blank";
    link.rel = "noopener";
    note.appendChild(link);
    wrap.appendChild(note);
    root.appendChild(wrap);
  }
  function init() {
    var root = document.getElementById("review-relay");
    if (!root) return;
    style();
    var feedUrl = root.getAttribute("data-feed") || "/feed.json";
    fetch(feedUrl, { cache: "no-store" })
      .then(function (res) {
        if (!res.ok) throw new Error("feed " + res.status);
        return res.json();
      })
      .then(function (feed) { render(root, feed); })
      .catch(function () { fallback(root, root.getAttribute("data-google")); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
