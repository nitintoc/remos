# 0011 CAD analyzer (M2 step 6)

**Decided**
- Open CASCADE through `cadquery-ocp-novtk` (no VTK: about 400 MB instead of 1.3 GB). The API
  image needs `libgl1`. Type stubs for the parts we use are in `backend/typings/OCP`, checked
  against the library by a test.
- The STEP file is untrusted. `cad_reader.py` runs as its own process (`python -I`, only PATH in
  its environment, its own temp folder), imports only the standard library and Open CASCADE, and has
  limits on memory (2 GB), processor time, file writes (1 MB) and core dumps. It is stopped
  after 60 s. Its output is thrown away, so file content never reaches the logs. This is not the
  gVisor sandbox (step 4). The analyzer is product code, not shop code.
- Errors: `cad_unreadable` (damaged or not STEP), `cad_no_solid`, `cad_timeout`, `cad_failed`
  (out of memory), `not_a_step_file` (the stored file's real type is not STEP).
- Units: Open CASCADE converts to mm. `unit_unclear` unless the file names exactly one known unit.
- Size is the bounding box, largest side first (not length, width and height along fixed axes).
- Holes: full cylindrical faces grouped by axis line and radius, with material around them. The
  ends are probed to tell through from blind. Part cylinders give `cylinders_not_recognised:n`.
  Holes closed at both ends give `holes_uncertain:n`, and touching holes on one axis give
  `holes_stepped:n`. Each step of a counterbore is its own row. None of these is a guess.
- Warnings travel next to the outputs, not as an output, so a test compares only measurements.
- Built-in tools are added to every shop at signup, and when tools are listed for older shops,
  by the shop's system actor. A unique index keeps one per shop. They start off and need a test
  confirmed by a person, like any tool.
- A saved test names a file by id and SHA-256, never by its storage path.
