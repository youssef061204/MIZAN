"use strict";

const tierButton = document.querySelector("[data-add-tier]");
if (tierButton) {
  tierButton.hidden = false;
  const tiers = document.querySelector("#tiers");
  tierButton.addEventListener("click", () => {
    if (tiers.children.length >= 50) return;
    const row = tiers.firstElementChild.cloneNode(true);
    row.querySelectorAll("input").forEach(input => { input.value = ""; });
    tiers.append(row);
    row.querySelector("input").focus();
    tierButton.disabled = tiers.children.length >= 50;
  });
}
document.querySelector("[data-print]")?.addEventListener("click", () => window.print());
