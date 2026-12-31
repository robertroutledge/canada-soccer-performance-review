(function () {
  var tip = document.getElementById("tip");
  function show(el) {
    var box = el.getBoundingClientRect();
    tip.textContent = el.getAttribute("data-tip");
    tip.hidden = false;
    var half = tip.offsetWidth / 2, mid = box.left + box.width / 2;
    tip.style.left = Math.max(half + 8, Math.min(document.documentElement.clientWidth - half - 8, mid)) + "px";
    tip.style.top = (box.top - 10) + "px";
  }
  function hide() { tip.hidden = true; }
  document.querySelectorAll("[data-tip]").forEach(function (el) {
    el.addEventListener("mouseenter", function () { show(el); });
    el.addEventListener("mouseleave", hide);
    el.addEventListener("click", function () { show(el); });
  });
  window.addEventListener("scroll", hide, { passive: true });
})();
