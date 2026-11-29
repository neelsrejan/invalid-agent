# Opportunity solution tree

Status: designed. No interview has been conducted, so this tree is a hypothesis, not a finding.

The outcome is a field-quality PM who can defend a weekly invalid-rate investigation without a model inventing a number. The opportunities below are guesses about that job. The solutions are what the repo already does. The experiments are the interviews and the usability test in this folder. None of those experiments has been run.

```mermaid
flowchart TD
  outcome["Outcome: a defensible weekly invalid-rate investigation"]
  o1["Opportunity: the rate and the spec are computed, not narrated"]
  o2["Opportunity: the plan, the risks, and the close-out stay inside the story week"]
  o3["Opportunity: a public reader can see the case and cannot write tickets"]
  s1["Solution: metrics and the numeric-fidelity guard"]
  s2["Solution: one plan, controls, and the week gate"]
  s3["Solution: owner passcode, caps, and read-only visitors"]
  e1["Experiment: five QC-lab interviews, planned"]
  e2["Experiment: usability test of the guided page, planned"]
  outcome --> o1
  outcome --> o2
  outcome --> o3
  o1 --> s1
  o2 --> s2
  o3 --> s3
  s1 --> e1
  s2 --> e1
  s3 --> e2
```

There are no quotes under these nodes. `DISCOVERY_LOG.md` is the place a real note would go after a session, and it is empty of findings on purpose.
