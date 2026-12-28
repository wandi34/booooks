// Reads the ISBN barcode of a book with the camera and searches for it.
// Browsers offer the camera only over HTTPS; Chrome on Android can read barcodes.
(async () => {
  if (!("BarcodeDetector" in window) || !navigator.mediaDevices) return;
  const formats = await BarcodeDetector.getSupportedFormats();
  if (!formats.includes("ean_13")) return;

  const detector = new BarcodeDetector({ formats: ["ean_13"] });
  const button = document.getElementById("scan");
  const dialog = document.getElementById("scanner");
  const video = dialog.querySelector("video");
  const message = dialog.querySelector("p");
  const instruction = message.textContent;
  let stream = null;

  function stop() {
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    video.srcObject = null;
  }

  async function look() {
    if (!stream) return;
    const codes = await detector.detect(video).catch(() => []);
    // The barcodes of books start with 978 or 979; others may be printed next to them.
    const isbn = codes.map((code) => code.rawValue).find((value) => /^97[89]\d{10}$/.test(value));
    if (isbn && stream) {
      dialog.close();
      const field = document.getElementById("q");
      field.value = isbn;
      field.form.requestSubmit();
    } else {
      setTimeout(look, 150);
    }
  }

  button.hidden = false;
  button.addEventListener("click", async () => {
    message.textContent = instruction;
    dialog.showModal();
    try {
      const camera = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1280 } },
      });
      stream = camera;
      // Closed while the browser was asking for permission
      if (!dialog.open) return stop();
      video.srcObject = camera;
      await video.play();
      look();
    } catch {
      stop();
      message.textContent = "The camera cannot be used. Please allow access in the browser settings.";
    }
  });
  dialog.querySelector("button").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", stop);
})();
