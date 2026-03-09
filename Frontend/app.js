const pdfInput = document.getElementById("pdfInput");
const processBtn = document.getElementById("processBtn");
const statusEl = document.getElementById("status");
const outputFormatEl = document.getElementById("outputFormat");
const apiBaseEl = document.getElementById("apiBase");
const useOcrEl = document.getElementById("useOcr");

function setStatus(message) {
  statusEl.textContent = message;
}

processBtn.addEventListener("click", async () => {
  const files = pdfInput.files;
  if (!files || files.length === 0) {
    setStatus("Please select one or more PDF files.");
    return;
  }

  processBtn.disabled = true;
  setStatus(`Uploading ${files.length} files...`);

  try {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }

    const outputFormat = outputFormatEl.value;
    const useOcr = useOcrEl.checked;

    const url = `${apiBaseEl.value.replace(/\/$/, "")}/api/invoices/extract?output_format=${outputFormat}&use_ocr=${useOcr}`;
    const response = await fetch(url, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      const errText = await response.text();
      throw new Error(`API error ${response.status}: ${errText}`);
    }

    const blob = await response.blob();
    const downloadName = outputFormat === "csv" ? "invoice_extract.csv" : "invoice_extract.xlsx";

    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = downloadName;
    document.body.appendChild(link);
    link.click();
    link.remove();

    setStatus(`Done. Downloaded ${downloadName}`);
  } catch (err) {
    setStatus(`Failed: ${err.message}`);
  } finally {
    processBtn.disabled = false;
  }
});
