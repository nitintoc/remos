# 0015 The document reader service (M2 step 7.2)

**Decided** (product owner accepted the step 7 defaults, 2026-12-26)
- `doc-reader` is a separate service, built like the sandbox runner: a standard-library HTTP
  server with a shared secret (generated at first start, passed by name). Docling runs only in a
  child process, one per document, with a 600 s limit; the container has 3 GB of memory.
- It gets the file's **bytes and checked type** from the API, never its name or path. It has no
  volumes, no database and only an internal network; the system is read-only, with no
  capabilities. A test checks this in the package's compose file.
- One document at a time. A second request is told "busy" at once, without its body being
  read, so memory stays bounded; the API tries again later. Reading and AI take turns (0014).
- Docling decides the format from the content. If that differs from the checked type, the file
  is "unreadable", so the reader never guesses.
- Answers: text blocks with the first and last page (Docling joins text that runs over pages),
  the page count, whether it stopped at 50 pages, and whether text was cut at 400,000
  characters. Or one of `unreadable`, `no_text`, `read_timeout`, `read_failed`. Child errors
  never pass on details. Logs hold path, status, size and duration only.
- Start-up proof: every model file matches `models.sha256`. The image build checks the same list
  and fails if a model changed upstream. The models come from Hugging Face's `main` revision, so
  a future build may need a new checked list.

**Not tested**: Outlook `.msg` (Docling lists it, no sample yet), photos taken with a phone, the
package build and install with the reader (step 10), and a computer with less memory.
