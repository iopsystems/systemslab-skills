# SystemsLab skills for agents

Three skills for people and agents who run experiments on SystemsLab, packaged
as a Claude Code plugin. This repository is both the plugin and the
marketplace it is installed from.

| Skill | Covers |
| --- | --- |
| `systemslab` | Naming the instance, writing and checking specs, staging inputs on a context, waiting within a time budget, reading logs and artifacts. Reference files for spec pitfalls, the CLI and MCP tools, placement and barriers, cloud-backed instances and Jsonnet. |
| `systemslab-study` | Studies of several arms: the context description, the arms decision table, the noise floor, the submission ledger, delegation and time limits, the verdict and the write-up. |
| `systemslab-metrics` | Querying recorded metrics, cutting a recording into phases, comparing arms, correlations, rezolus offline, profiling inside a job. |

The `systemslab` skill's `scripts/` directory holds helpers that the other two
also use. They need Python 3.9 or later and the `systemslab` CLI on `PATH`:

| Script | Does |
| --- | --- |
| `sl-preflight SPEC [-p K=V]` | Renders a spec and reports shell syntax errors, unmatched barriers, jobs that cannot be placed together, interpolation leftovers and renamed artifacts. |
| `sl-wait ID... [--context C] [--budget S]` | Waits for experiments within a time budget, printing job states and queue position; the exit code gives the outcome. |
| `sl-study new / submit / status` | Creates a described context with staged inputs, submits arms with a ledger, resumes. |
| `sl-collect` | Reads `RESULT key=value` lines from job stdout into a TSV, with medians, ratios to a baseline and an A-vs-A floor. |

Tests:

```sh
python3 -m unittest discover -s plugins/systemslab/skills/systemslab/scripts -p 'test_*.py'
```

## Install

Claude Code, from any directory:

```sh
claude plugin marketplace add iopsystems/systemslab-skills
claude plugin install systemslab@systemslab
```
The skills are then available as `systemslab:systemslab`,
`systemslab:systemslab-study` and `systemslab:systemslab-metrics`, and are
chosen automatically from their descriptions.
`claude plugin marketplace update systemslab` picks up changes.

Codex reads user skills from `~/.agents/skills`. Clone this repository and
link the skill directories:

```sh
git clone https://github.com/iopsystems/systemslab-skills
cd systemslab-skills
mkdir -p ~/.agents/skills
for s in systemslab systemslab-study systemslab-metrics; do
  ln -s "$PWD/plugins/systemslab/skills/$s" ~/.agents/skills/$s
done
```

The skills refer to each other's files with relative paths
(`../systemslab/scripts/sl-wait`), so keep the three directories side by side.

## Maintaining

- Keep instance-specific detail out: host names, tags, URLs, people and
  customers. Put that in the user's own notes or a project's instructions.
- Point to the SystemsLab guides (the MCP `read_guide` tool) rather than
  repeating them. These skills cover what goes wrong and the order of work.
- Check every command against `systemslab <command> --help` and every claim
  about behaviour against the SystemsLab source before adding it. Readers of
  this repository may not have the source, so cite commands and guides, not
  source paths.
- Run the tests, and `sl-preflight` on each file in
  `plugins/systemslab/skills/systemslab/templates/`, after changing a script
  or a template. CI runs the tests on Python 3.9 and 3.13; the ones that need
  the `systemslab` CLI skip there.

## License

Licensed under either of the [Apache License, Version 2.0](LICENSE-APACHE)
or the [MIT license](LICENSE-MIT), at your option. Unless you state
otherwise, any contribution you submit for inclusion in this repository is
dual-licensed the same way, without additional terms.
