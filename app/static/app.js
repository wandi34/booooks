// Forms marked data-guard hold text that would be lost when leaving the page.
const unsaved = new Set();

document.addEventListener("input", (event) => {
  const form = event.target.form;
  if (form && "guard" in form.dataset) unsaved.add(form);
});

window.addEventListener("beforeunload", (event) => {
  if (unsaved.size) event.preventDefault();
});

document.addEventListener("submit", (event) => {
  if (!navigator.onLine && event.target.method === "post") {
    event.preventDefault();
    alert("You are offline. Nothing was saved.");
    return;
  }
  unsaved.delete(event.target);
  if (unsaved.size && !confirm("You have unsaved changes elsewhere on this page. Continue without saving them?")) {
    event.preventDefault();
    unsaved.add(event.target);
    return;
  }
  unsaved.clear();

  // Prevent a second click. Forms marked data-wait can take a few seconds.
  const button = event.submitter;
  if (!button) return;
  button.dataset.label = button.textContent;
  // After this event, so the form is still sent.
  setTimeout(() => {
    button.disabled = true;
    if ("wait" in event.target.dataset) button.textContent = "Please wait…";
  });
});

// The browser may restore the page as it was left when going back.
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("button[data-label]")) {
    button.disabled = false;
    button.textContent = button.dataset.label;
  }
});

// On small screens the categories scroll sideways: bring the current one into view.
const current = document.querySelector(".categories [aria-current]");
if (current) current.parentElement.scrollLeft = current.offsetLeft - 48;

// Choosing "Read" suggests today, in the reader's time zone.
document.addEventListener("change", (event) => {
  if (event.target.name !== "status" || event.target.value !== "read") return;
  const date = event.target.form.elements.read_on;
  if (date.value) return;
  const now = new Date();
  const pad = (number) => String(number).padStart(2, "0");
  date.value = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
});

// Refuse files that are too large before sending them.
document.addEventListener("change", (event) => {
  const { files, dataset } = event.target;
  if (!files || !dataset.max) return;
  const tooLarge = files[0]?.size > Number(dataset.max);
  event.target.setCustomValidity(tooLarge ? "This file is too large." : "");
  event.target.reportValidity();
});

// Timeline: mark the year that is on screen.
const years = [...document.querySelectorAll(".years a")];
if (years.length) {
  const markYear = () => {
    const passed = years.filter(
      (link) => document.querySelector(link.hash).getBoundingClientRect().top < innerHeight / 3,
    );
    // At the very end, short sections cannot reach the top any more.
    const atEnd = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
    const now = atEnd ? years.at(-1) : (passed.at(-1) ?? years[0]);
    for (const link of years) {
      if (link === now) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
  };
  document.addEventListener("scroll", markYear, { passive: true });
  markYear();
}

const offlineNote = document.querySelector(".offline-note");
function showConnection() {
  if (offlineNote) offlineNote.hidden = navigator.onLine;
}
window.addEventListener("online", showConnection);
window.addEventListener("offline", showConnection);
showConnection();

// Keep a copy for reading offline, and refresh it after changes and on the shelf.
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js");
  const changed = /[?&](saved|uploaded)=/.test(location.search) || location.hash === "#quotes";
  if (location.pathname === "/" || changed) {
    navigator.serviceWorker.ready.then((worker) => worker.active.postMessage("sync"));
  }
}
