// The support page's live data: the file the Skraft app reads (scripts/community.py), laid out
// as its « Soutenir Skraft » box does. Without it, the page keeps the amounts and links of its
// HTML, and shows no donors.
(function () {
  "use strict";
  var VERSION = 1, FACES = 5, PATRONS = 4, DONORS = 6;
  var DATA = "/community/";
  var lang = document.documentElement.lang;
  // The app's texts (locales/, `support`).
  var T = { fr: {
    decimal: ",", month: "/ mois", year: "/ an", patron: "Mécène", anonymous: "Anonyme",
    none: "Soyez le premier à soutenir Skraft !",
    money: function (v, s) { return v + "\u00a0" + s; },
    people: function (n) { return integer(n) + (n > 1 ? " personnes" : " personne"); },
    donors: function (n) { return integer(n) + (n > 1 ? " donateurs" : " donateur"); },
    received: function (a) { return a + " cette année"; },
    others: function (n) { return "et " + integer(n) + (n > 1 ? " autres" : " autre"); }
  }, de: {
    decimal: ",", month: "/ Monat", year: "/ Jahr", patron: "Förderer", anonymous: "Anonym",
    none: "Unterstützen Sie Skraft als Erste oder Erster!",
    money: function (v, s) { return v + "\u00a0" + s; },
    people: function (n) { return integer(n) + (n === 1 ? " Person" : " Personen"); },
    donors: function (n) { return integer(n) + " Spender"; },
    received: function (a) { return a + " in diesem Jahr"; },
    others: function (n) { return "und " + integer(n) + (n === 1 ? " weiterer" : " weitere"); }
  }, en: {
    decimal: ".", month: "/ month", year: "/ year", patron: "Patron", anonymous: "Anonymous",
    none: "Be the first to support Skraft!",
    money: function (v, s) { return s + v; },
    people: function (n) { return integer(n) + (n === 1 ? " person" : " people"); },
    donors: function (n) { return integer(n) + (n === 1 ? " donor" : " donors"); },
    received: function (a) { return a + " this year"; },
    others: function (n) { return "and " + integer(n) + (n === 1 ? " other" : " others"); }
  } }[lang];
  var SYMBOLS = { EUR: "€", USD: "$", GBP: "£" };
  var HUES = ["#d97326", "#3a85bd", "#4f9a5f", "#a055b3", "#c44f64", "#3f968e"];

  function $(selector, from) { return (from || document).querySelector(selector); }

  function el(tag, className, text) {
    var e = document.createElement(tag);
    if (className) e.className = className;
    if (text) e.textContent = text;
    return e;
  }

  function integer(n) { return String(n).replace(/\B(?=(\d{3})+$)/g, "\u202f"); }

  function money(cents, currency) {
    var value = integer(Math.floor(cents / 100)), rest = cents % 100;
    if (rest) value += T.decimal + String(rest).padStart(2, "0");
    return T.money(value, SYMBOLS[currency] || currency);
  }

  function link(url, text) {
    var a = el("a", "", text);
    a.href = url;
    return a;
  }

  // A donor's colour, the one the app gives them.
  function hue(name) {
    var sum = new TextEncoder().encode(name).reduce(function (h, b) { return (Math.imul(h, 31) + b) >>> 0; }, 0);
    return HUES[sum % HUES.length];
  }

  // A donor's round: their picture, else their initials.
  function face(who) {
    var initials = who.name
      ? who.name.split(/\s+/).map(function (w) { return Array.from(w)[0] || ""; })
          .filter(function (c) { return /[\p{L}\p{N}]/u.test(c); }).slice(0, 2).join("").toUpperCase()
      : "?";
    var round = el("span", "face", initials);
    round.setAttribute("aria-hidden", "true");
    round.style.background = who.name ? hue(who.name) : "#969696";
    if (!who.avatar) return round;
    var img = el("img", "face");
    img.alt = "";
    img.onerror = function () { img.replaceWith(round); };
    img.src = DATA + who.avatar;
    return img;
  }

  function tiers(data) {
    var known = data.tiers.filter(function (t) { return t.key; });
    if (!known.length) return;
    document.querySelectorAll("[data-tier]").forEach(function (tile) {
      var tier = known.find(function (t) { return t.key === tile.dataset.tier; });
      tile.hidden = !tier;
      if (!tier) return;
      tile.href = tier.url + "?interval=" + (tier.interval || "month");
      if (tier.amount) {
        $(".price b", tile).textContent = money(tier.amount, tier.currency);
        $(".price small", tile).textContent = T[tier.interval] || "";
      }
      if (tier.donors > 0) {
        var people = el("span", "people"), faces = el("span");
        tier.faces.slice(0, FACES).forEach(function (f) { faces.append(face(f)); });
        people.append(faces, T.people(tier.donors));
        tile.append(people);
      }
    });
    var free = data.tiers.find(function (t) { return !t.key && t.type === "DONATION"; });
    $("[data-free]").href = free ? free.url : data.donate;
  }

  function donor(who) {
    var li = el("li"), text = el("span", "who"), name = who.name || T.anonymous;
    text.append(who.url ? link(who.url, name) : el("span", "", name));
    if (who.patron) text.append(el("small", "", T.patron));
    li.append(face(who), text);
    return li;
  }

  function backers(data) {
    var patrons = data.donors.filter(function (d) { return d.patron; }).slice(0, PATRONS);
    var donors = data.donors.filter(function (d) { return !d.patron; }).slice(0, DONORS);
    var others = data.donor_count - patrons.length - donors.length;
    if (data.donor_count > 0) {
      var received = money(data.year_received.amount, data.year_received.currency);
      $(".totals").textContent = T.donors(data.donor_count) + "  ·  " + T.received(received);
    }
    $(".patrons").append.apply($(".patrons"), patrons.map(donor));
    $(".donors").append.apply($(".donors"), donors.map(donor));
    if (!data.donors.length) $(".others").textContent = T.none;
    else if (others > 0) $(".others").append(link(data.collective + "#section-contributors", T.others(others) + " ↗"));
    $(".backers").hidden = false;
  }

  fetch(DATA + "community.json").then(function (r) {
    if (!r.ok) throw new Error("community.json: " + r.status);
    return r.json();
  }).then(function (data) {
    if (data.version !== VERSION) return;
    tiers(data);
    backers(data);
  }).catch(function (e) { console.warn(e); });
})();
