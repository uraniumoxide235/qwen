// ---------- upload ----------
const uploadBtn = document.getElementById("upload-btn");
const fileInput = document.getElementById("file-input");
const uploadTray = document.getElementById("upload-tray");

if (uploadBtn && fileInput && uploadTray) {
  uploadBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", async () => {
    if (!fileInput.files || !fileInput.files.length) return;
    const fd = new FormData();
    for (const f of fileInput.files) fd.append("files", f);
    try {
      const res = await fetch("/api/workspace/upload", { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        uploadTray.innerHTML = `<span class="upload-error">${escapeHtml(data.error || "Upload blocked")}</span>`;
        fileInput.value = "";
        return;
      }
      for (const item of data.files || []) {
        const chip = document.createElement("span");
        chip.className = "upload-chip";
        chip.textContent = `${item.name} (${item.size}B)`;
        uploadTray.appendChild(chip);
      }
      if (data.files && data.files.length) {
        const rels = data.files.map((x) => x.rel_path).join(", ");
        input.value = (input.value.trim() ? input.value.trim() + "\n" : "") + `[Uploaded: ${rels}]`;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    } catch (err) {
      uploadTray.innerHTML = `<span class="upload-error">${escapeHtml(String(err))}</span>`;
    }
    fileInput.value = "";
  });
}
