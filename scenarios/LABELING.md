# How these 22 files were labeled

Each file is a synthetic case. Nobody interviewed a lab, and no clinician marked a cause. The label is the `eval` block in the YAML, written when the file was built.

- `expect_cause` is the call the evidence ranker should make from the table at week 0.
- The ranker does not read the `eval` block. The note in that block says so.
- `holdout: true` marks a file that was not used to choose the evidence gates. Four files are held out. The gates are the Session 3 constants. They were not refit on this set.
- `below_bar: true` means the injected bump was built to stay under the evidence bar. The correct call is `no_single_cause`. `weak_lot` is that file.
- A red herring (`herring_*.yaml`) puts a wrong cause in the week-0 note. `root_cause.true.type` is the label. `expect_cause` matches that true type, not the note.
- Other files set `expect_cause` to `root_cause.type`.

This is a designed check on seeded rates. It is not a calibration to a hospital population, and it is not a clinical accuracy claim.
