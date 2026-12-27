# 0008: M2 step 1, feasibility checks

Date: 2026-12-25. Status: results; the model choice is a first recommendation, compared further in step 9 (0019).
Update 2026-12-27: the STEP reader is now cadquery-ocp 8.0.1.2.0, the same Open CASCADE 8.0.1; 8.0.1.1.0 was withdrawn upstream for missing licence texts (docs/licences.md).
Machine: the dev laptop (Intel Iris Xe, 8 threads, 16 GB), like most pilot PCs.

**Sandbox (spec 4.6 question 3): gVisor runs inside the WSL package.** gVisor release-20261225.0,
`--platform=systrap --network=none`, tested inside image 0.1.0-m1b. In a box with no network,
read-only files, user 65534, no capabilities, no new privileges and memory and process limits:
network (internet, API, database) blocked; package files, Docker data and Windows drives
not visible; memory and process limits hold; each run starts clean; the runner can kill a run.
Empty script: 0.4 s. One finding from the test setup: a box built from the API image inherits its
settings, so the sandbox needs its own fixed image (spec 9.5), checked by a test.

**STEP reader: cadquery-ocp 8.0.1.1.0** (Apache-2.0 bindings, Open CASCADE 8, LGPL-2.1 with
exception), pip wheels for Python 3.12. The spec block (100 × 60 × 20, four Ø10 through holes)
measures 113.7 cm³ as required; the bearing bracket fixture reads in 0.11 s. Open CASCADE 8 renamed
some calls (`TopoDS.Face`, box corners), so examples from older versions do not work as written.
Telling holes from other round faces is the real work of the analyzer.

**Local AI on integrated graphics: use the processor.** Five fixed cases (English and German request
for quote, reading a drawing image, an email with planted instructions, a German reply), answers
forced into a JSON schema, reasoning off:

| Model (Q4_K_M, Apache-2.0) | Files | Checks | Text speed | Drawing |
|---|---|---|---|---|
| Qwen3.5-4B, processor | 3.3 GB | 21 / 23 | 8–10 tokens/s | 36 s |
| Gemma 4 E4B, processor | 5.7 GB | 20 / 23 | 7–9 tokens/s | 26 s |
| Qwen3.5-4B, Intel graphics (SYCL) | 3.3 GB | 19 / 23 | about 7 tokens/s | 50 s |

- Vulkan cannot reach the graphics inside WSL: neither the llama.cpp nor Debian's Mesa includes the
  "dozen" driver. Intel's SYCL image reaches it, but needed three workarounds, ran out of graphics
  memory with default settings, was slower than the processor and answered one German case in
  English. Not worth shipping for integrated graphics.
- Both models wrote dates as "15 March 2027" when asked for YYYY-MM-DD in words only: date formats
  must be enforced by the schema.
- The planted instruction: Qwen flagged it but copied the fake price; Gemma ignored the price but did
  not flag it. Confirms rules 6 and 10: prices only from tools, document text only as quoted data.
- First recommendation: **Qwen3.5-4B** on the processor (smaller, a little better and faster on
  text). Gemma 4 E4B stays the second candidate; step 9 runs more cases on both.
- llama-server note: it refuses image addresses on the local network by default; Rem Foundry
  sends images as base64 only.
