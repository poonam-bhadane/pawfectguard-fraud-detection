(function () {
  var PAW = '<svg class="paw" viewBox="0 0 32 32" width="24" height="24" aria-hidden="true"><g fill="#1f8a4c"><ellipse cx="16" cy="21" rx="8" ry="6.5"/><ellipse cx="6.5" cy="13" rx="3" ry="4" transform="rotate(-20 6.5 13)"/><ellipse cx="12.5" cy="7.5" rx="3" ry="4.2" transform="rotate(-6 12.5 7.5)"/><ellipse cx="19.5" cy="7.5" rx="3" ry="4.2" transform="rotate(6 19.5 7.5)"/><ellipse cx="25.5" cy="13" rx="3" ry="4" transform="rotate(20 25.5 13)"/></g></svg>';
  var pages = [["index.html", "The problem"], ["try.html", "Try it"], ["dashboard.html", "Dashboard"], ["how-it-works.html", "How it works"]];
  var active = document.body.getAttribute("data-page");
  var html = '<nav class="nav"><div class="wrap"><a class="brand" href="index.html">' + PAW + '<b>Pawfect<span>Guard</span></b></a><ul>' +
    pages.map(function (p) {
      return '<li><a class="link' + (p[0] === active ? " active" : "") + '" href="' + p[0] + '">' + p[1] + "</a></li>";
    }).join("") + "</ul></div></nav>";
  document.getElementById("nav").innerHTML = html;
})();

window.fmt = {
  n: function (x) { return Number(x).toLocaleString("en-US"); },
  eur: function (x) { return "\u20ac" + Number(x).toLocaleString("en-US", { maximumFractionDigits: 0 }); },
  pct: function (x, d) { return Number(x).toFixed(d == null ? 1 : d) + "%"; }
};
