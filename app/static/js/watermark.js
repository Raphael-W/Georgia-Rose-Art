(() => {
  const uploadBtn = document.getElementById("uploader");
  const picker = document.getElementById("imagePicker");
  const photoCanvas = document.getElementById("photo_canvas");
  const downloadBtn = document.getElementById("download-watermark");
  const entireFrame = document.getElementById("watermark-photo");

  // Change this to your API endpoint:
  const ENDPOINT = "/api/watermark";

  async function uploadImage(file) {
    const form = new FormData();
    form.append("image", file, file.name);

    photoCanvas.parentElement.style.aspectRatio = '0.8';
    photoCanvas.innerHTML = `<p class="submissionEmpty">Generating watermark...</p>`;
    entireFrame.classList.add("loading");
    uploadBtn.classList.add("disabled");

    const res = await fetch(ENDPOINT, {
      method: "POST",
      body: form,
      credentials: "same-origin",
    });

    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`Server returned ${res.status}. ${text}`.trim());
    }

    const contentType = res.headers.get("content-type") || "";
    if (!contentType.startsWith("image/")) {
      const text = await res.text().catch(() => "");
      throw new Error(`Expected image response, got: ${contentType}\n${text}`);
    }

    const blob = await res.blob();
    return { blob, contentType };
  }

  function showResult(blob, contentType) {
    const url = URL.createObjectURL(blob);
    photoCanvas.innerHTML = `<img class="loaded" src="${url}" alt="preview">`;
    photoCanvas.parentElement.style.aspectRatio = 'unset';
    downloadBtn.href = url;
    downloadBtn.classList.remove("disabled");
    uploadBtn.classList.remove("disabled");
    entireFrame.classList.remove("loading");
  }

  uploadBtn.addEventListener("click", (e) => {
    e.preventDefault();
    picker.click();
  });

  picker.addEventListener("change", async () => {
    const file = picker.files && picker.files[0];
    if (!file) return;

    try {
      const { blob, contentType } = await uploadImage(file);
      showResult(blob, contentType);
    } catch (err) {
      console.error(err);
    } finally {
    }
  });
})();