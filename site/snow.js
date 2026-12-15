// Gentle falling snow. Purely decorative: skipped for people who prefer reduced motion.
(() => {
  "use strict";
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const FLAKES = 28;
  const layer = document.createElement("div");
  layer.className = "snow";
  layer.setAttribute("aria-hidden", "true");

  for (let i = 0; i < FLAKES; i++) {
    const flake = document.createElement("span");
    flake.className = "snowflake";
    flake.textContent = i % 3 === 0 ? "❅" : "❄";
    flake.style.left = `${Math.random() * 100}%`;
    flake.style.fontSize = `${(0.7 + Math.random() * 1.1).toFixed(2)}rem`;
    flake.style.animationDuration = `${(9 + Math.random() * 11).toFixed(1)}s`;
    flake.style.animationDelay = `-${(Math.random() * 20).toFixed(1)}s`;
    flake.style.setProperty("--drift", `${Math.round(Math.random() * 80 - 40)}px`);
    layer.appendChild(flake);
  }

  document.body.appendChild(layer);
})();
