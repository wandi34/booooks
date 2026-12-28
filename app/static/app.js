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

// Switching on "I have read it" suggests today, in the reader's time zone.
document.addEventListener("change", (event) => {
  if (event.target.name !== "is_read" || !event.target.checked) return;
  const date = event.target.form.elements.read_on;
  if (date.value) return;
  const now = new Date();
  const pad = (number) => String(number).padStart(2, "0");
  date.value = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
});
