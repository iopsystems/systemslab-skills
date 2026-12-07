---
name: systemslab-study
description: Design, run and report a SystemsLab study that compares arms (builds, configurations, kernels, hardware) so the result means what it says. Write the question, baseline and refuting prediction into a context description before submitting; choose one experiment per arm or interleaved rounds inside one job from a decision table; include an identical baseline-again arm to measure the noise floor; keep a ledger of every submission so another session can score or resume it; submit early under a time limit and hand off the ids; collect with medians against the floor; write the findings back. Use when planning an A/B or sweep on SystemsLab, when several arms or repetitions are involved, when handing SystemsLab work to another agent, when results from several experiments need a verdict, and when writing up a study for other people.
---

# Running a study on SystemsLab

A study is one question answered by comparing arms. On SystemsLab it is one
context holding many experiments. This skill covers the design, the
submission and the verdict. The `systemslab` skill covers spec mechanics, and
its `scripts/` directory has the helpers named here: `sl-study`, `sl-wait`,
`sl-collect`. Run them by absolute path, `<directory of this
SKILL.md>/../systemslab/scripts/<name>`; the examples write
`../systemslab/scripts/`.

## 1. Write the description first

Create the context with a description before submitting anything. Use
`references/description.md` as the template. It records:

- the question;
- what varies and what is held fixed;
- the baseline;
- the prediction, with the result that would refute it.

Writing the prediction first prevents fitting the result to a story
afterwards. The first paragraph is the context's summary in lists, so make it
the question in one or two sentences.

```sh
../systemslab/scripts/sl-study new study/ --name <study> --description-file desc.md \
    --src <repo> --upload <input> ...
```

## 2. Choose the arms

- **Baseline.** Every study has one, named in the description.
- **Baseline again.** Add a second arm identical to the baseline, under its
  own label. The difference between the two is the noise floor. A
  candidate's difference from the baseline means nothing until it is
  compared with that floor. `sl-collect --control` computes it.
- **A control.** Where the mechanism under test predicts no effect for some
  case, add that case as an arm. If the control moves as much as the
  candidate, the effect has another cause.
- **Dose.** When a knob is the suspect, test three levels of it rather than
  two. An effect that does not scale with the knob has another cause.
- **Repetitions.** Get the floor before choosing the count. Four runs a side
  is a reasonable start; a floor wider than the effect you are looking for
  needs more runs or a quieter setup.

## 3. One experiment per arm, or rounds inside one job

| Situation | Arms |
| --- | --- |
| Each arm needs fresh state that cannot be reset inside a job: a new instance, a reformatted device, a reboot | One experiment per arm |
| A cloud-backed tag, where capacity scales with demand | One experiment per arm |
| Arms that run for hours | One experiment per arm, or rounds that save each arm's result as it finishes |
| A static host reserved for the study, a deep queue, short arms, an expensive boot or build | Rounds inside one job (`references/rounds.md`) |

One experiment per arm gives each arm a clean host and lets the scheduler
spread them. `sl-study submit` interleaves arms across repetitions with
`--order shuffle` (the default) or `--order rotate`, so drift over time
spreads across arms instead of landing on one.

Rounds inside one job keep every arm on one host session and interleave them
at the finest grain. That only works when four rules are followed:
- rotate the arm order every round;
- include the baseline-again arm;
- reset the state each arm depends on;
- write each arm's result row as it completes.

A job that times out after round six with rows written only at the end loses
all six rounds.

Compare arms by value only on one host or one instance type. Record the host
or instance type in every result row and in the description.

## 4. Submit, with a ledger

```sh
../systemslab/scripts/sl-preflight spec.toml -p ARM=baseline       # once per distinct shape
../systemslab/scripts/sl-study submit study/ spec.toml arms.json --reps 4 --dry-run
../systemslab/scripts/sl-study submit study/ spec.toml arms.json --reps 4
```

`arms.json` is a JSON array, one object per arm: `label` plus the spec
parameters. `sl-study` appends each submission to `study/submitted.tsv` as it
returns, and records the seed and order in `study/study.json`. Another
session can then score the study, or resume it with `--skip-done`. Commit the
study directory, or put it where the next session will find it.

Before submitting work that launches cloud instances, state the cost
(`../systemslab/references/cloud.md`) and get agreement.

## 5. Who submits, and time limits

When the work is split across agents, the coordinating session submits and
owns the ids. A delegated agent writes and checks specs, and scores runs it
is handed. It does not submit, because an agent that hits its time limit
while blocked on a wait leaves running experiments that nobody has recorded.

A delegated task that involves SystemsLab names in its body:
- the instance URL;
- the context id, or that the agent must not create one;
- whether the agent may submit, and its budget in runs, hours and money;
- the ledger path;
- what to hand back: the experiment ids and the ledger, even when nothing
  has finished.

Under any time limit:
1. Submit early.
2. Write the context id and the ledger path where the next session reads
   (a handoff, a PR body, a journal entry).
3. Stop before the limit.

`sl-wait --budget` returns with exit 3 when its budget runs out and leaves
the experiments running, so a later session can score them.

Leave `--priority` at its default unless the user asks for another value.
Never cancel or reprioritise experiments you did not submit.

## 6. Collect and decide

```sh
../systemslab/scripts/sl-wait --context <ctx> --budget 540
../systemslab/scripts/sl-collect --study study/ --metric tput --baseline baseline --control baseline-again
```

`sl-collect` writes `results.tsv` with one row per `RESULT` line, then prints
for each metric and label: n, median, min and max. It also prints each arm's
ratio to the baseline, the floor, and whether each difference falls within
the floor.

- An experiment that failed, or printed no `RESULT` line, is listed as
  missing. It never counts as a zero. Three of four runs is n=3; say so.
- Report the median and the range, not the best run.
- A difference inside the floor is "no difference measured", whatever its
  sign.
- A wide range in one arm and not the others usually means something in that
  arm is unstable. Read its logs before averaging it away.
- When a knob changes nothing, read the code that consumes it before saying
  it has no effect. Another bound may always win.
- When the result is identical across arms that should differ, check the
  measurement before interpreting it.
- Mean throughput does not show a stall; look at the tail latency or the
  per-interval metrics (the `systemslab-metrics` skill).

## 7. Write it back

Add a results section to the context description:
- a table with n per arm;
- the floor;
- the verdict against the prediction;
- what was measured, as distinct from what was inferred;
- anything that ran but was excluded, and why.

```sh
systemslab context describe <ctx> --file desc.md
systemslab context complete <ctx>      # once no more experiments will join
```

Record a refuted prediction or a knob that changed nothing in the
description too, so the next person does not repeat the runs.

For readers outside the session (a team, a reviewer), also write a notebook:
`references/notebook.md` has the structure and the commands. A notebook is
optional for a study only you will read.

## Never

- Never submit before the context has a description with a prediction.
- Never quote a difference without the floor measured in the same study.
- Never count a failed or silent run as a value.
- Never let a delegated agent submit unless its task says it may, with a
  budget.
- Never block past a time limit waiting for results; hand off the ids
  instead.
