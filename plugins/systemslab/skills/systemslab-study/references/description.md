# Context description template

Write this before the first submission and pass it to `context new
--description-file` (or `sl-study new --description-file`). The first
paragraph is the summary shown in context lists. Add the results section
when the study is scored, with `context describe <ctx> --file desc.md`.

```markdown
Does <change> improve <metric> for <workload> on <hardware or instance type>,
compared with <baseline>?

## Setup

- Varies: <the parameter and its values, one per arm>.
- Fixed: <build or commit, kernel, instance type or host, dataset, duration,
  client configuration>.
- Arms: `baseline`, `baseline-again` (identical, for the noise floor),
  `<candidate>`, and `<control>` where the mechanism predicts no change.
- Repetitions: <n> per arm, order <shuffled with seed S | rotated>.
- Source: `<src-sha12.tgz>` from <repository> at <commit>.
- Ledger: <path to study.json and submitted.tsv>.

## Prediction

<candidate> raises <metric> by at least <x>% over baseline, outside the
floor measured between baseline and baseline-again. <control> moves by less
than the floor.

Refuted if: <candidate> is within the floor of baseline, or <control> moves
as much as <candidate>.

## Results

<filled in after scoring>

| Arm | n | median <metric> | min | max | vs baseline |
| --- | --- | --- | --- | --- | --- |
| baseline | | | | | 1.000 |
| baseline-again | | | | | (floor) |
| <candidate> | | | | | |

- Floor: <x>%.
- Verdict: <prediction held | refuted | inconclusive>, because <reason>.
- Measured: <what the numbers show directly>.
- Inferred: <what rests on reading code or on one run>.
- Excluded: <runs that failed or printed no result, with ids and why>.
```

Keep names that identify a customer, a private product or a person out of
descriptions on a shared instance unless the instance is meant to hold them.
