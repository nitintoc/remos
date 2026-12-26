# 0014 Reading documents with Docling: feasibility (M2 step 7)

**Checked** 2026-12-26 on the development laptop (WSL, 8 threads, 7.8 GB), CPU only, with fictional
samples, each read in a fresh container with `--network none`, 3 GB memory and 4 processors.

| Sample | Result | Time (model load + reading) | Peak memory |
|---|---|---|---|
| Purchase order, text PDF, 1 page | all key values | 5–9 s + 13–15 s | 1.1 GB |
| Same order, scanned PDF / PNG | all key values | 5 s + 7–11 s | 1.4 GB |
| Word quote, Excel price list, `.eml` email | all key values | 4 s + under 1 s | 0.4 GB |
| 60-page PDF, limited to 50 pages | 50 pages read | 4 s + 74–82 s | 1.9 GB |

**Versions to pin**: docling 2.159.2 (docling-core 2.110.0, docling-ibm-models 4.0.6, docling-parse
7.29.1), torch 2.16.0+cpu, torchvision 0.29.2+cpu, onnxruntime 1.32.0, rapidocr 3.10.1, Python 3.12.

**Findings**
- Offline works when the models are in the image (`artifacts_path`). A missing model stops with
  a clear error; nothing is downloaded.
- Only three models are needed: page layout (heron, 164 MB, Apache-2.0), tables (TableFormer
  in docling-models, 342 MB, CDLA-Permissive-2.0: its licence text must ship) and scan reading
  (PP-OCRv6 small via RapidOCR, ONNX, about 31 MB; Apache-2.0 upstream at PaddleOCR, to confirm).
- Scan reading must use the ONNX engine. The PyTorch engine needs an old-format model file that
  PyTorch only loads with `weights_only=False`, which lets a file run code. Not used.
- Package: **1.24 GB compressed**, about 2.7 GB unpacked (less than the 2–3 GB estimated).
- Same time as the local AI (3.1 GB): memory fits (at least 2.7 GB stayed free), but the AI
  answer took 86 s instead of 24 s and the reading 107 s instead of 82 s. **Reading and AI take
  turns.**
- Page footers ("Page 50 of 60") are left out of the text as page furniture. In scans, a table
  column can come out as a separate text block, so values and their row may be apart.
- German scans read correctly with the default recogniser: umlauts, ß, € and Ø (as ∅) in a
  blurred, slightly rotated scan, all words right, 12.5 s.

**Not checked**: photos taken with a phone, real supplier documents, DXF and
Outlook `.msg` (not in Docling's formats; handled as planned).
