for (const picker of document.querySelectorAll(".picker")) {
  const list = picker.querySelector("select"), image = picker.querySelector("img");
  function preview() {
    const url = list.selectedOptions[0]?.dataset.url;
    image.hidden = !url;
    if (url) image.src = url;
  }
  list.addEventListener("change", preview);
  preview();
}

for (const zone of document.querySelectorAll(".drop")) {
  const input = zone.querySelector("input"), caption = zone.querySelector("span");
  // The transparent native input covers the whole zone and handles clicks and drops.
  input.addEventListener("change", () => {
    caption.textContent = input.files[0]?.name || "或拖放一个文件到这里";
    zone.classList.remove("dragging");
  });
  input.addEventListener("dragenter", () => zone.classList.add("dragging"));
  for (const event of ["dragleave", "drop"]) {
    input.addEventListener(event, () => zone.classList.remove("dragging"));
  }
}

const panel = document.querySelector("#tasks");
async function refreshTasks() {
  try {
    const response = await fetch("/tasks", {cache:"no-store"});
    if (response.ok) {
      const html = await response.text();
      if (panel.dataset.last !== html) {
        panel.innerHTML = html;
        panel.dataset.last = html;
      }
    }
  } finally {
    if (panel.querySelector('[data-active="1"]')) setTimeout(refreshTasks, 1200);
  }
}
if (panel.querySelector('[data-active="1"]')) refreshTasks();

for (const tip of document.querySelectorAll(".hint")) {
  tip.addEventListener("click", () => tip.focus());
  tip.addEventListener("keydown", e => { if (e.key === "Escape") tip.blur(); });
}

