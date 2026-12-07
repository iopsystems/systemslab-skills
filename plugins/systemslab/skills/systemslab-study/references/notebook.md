# Writing a study up as a notebook

A notebook is for readers outside the session. It draws charts and KPI
tables live from the experiments, so it references data instead of copying
numbers. The MCP tool `notebook_markdown_guide` is the full syntax reference;
read it before writing chart blocks.

## Structure

~~~markdown
---
title: <question, short>
context: <context id>
---

> [!IMPORTANT]
> <one-sentence verdict, with the floor: "candidate raises throughput 9%
> (floor 0.5%, n=4 per arm)">

## Question and prediction

<the question and the refuting prediction from the context description>

## Setup

<what varied, what was fixed, hardware or instance type, the source commit,
and a mention of [the study](/context/<id>)>

## Results

<a table with n per arm, the floor, and ratios, from sl-collect>

```systemslab chart
title: Throughput over time, one line per arm
view: line
query: <PromQL; check it first with systemslab promql>
unit: ops/s
experiments:
- <baseline experiment id>
- <candidate experiment id>
width: wide
```

## What this does not show

<limits: one host type, one workload, inferences that rest on reading code,
excluded runs>
~~~

## Commands

```sh
systemslab notebook push notes.md              # creates it; rewrites the file with its id
systemslab notebook pull <id> -o notes.md      # before editing an existing one
systemslab notebook list
```

- Link entities as `/experiment/<id>` or `/context/<id>`. The link becomes a
  mention showing the entity's current name.
- Test each chart query with `systemslab promql --experiment <id> '<query>'`
  first. An unknown metric name gives an empty chart, not an error.
- A push fails if someone changed the notebook since your revision. Pull
  again and reapply your edits; there is no forced overwrite.
- A KPI table needs KPIs the server defines (a recognised benchmark) or that
  the spec declares (`kpis` in a Jsonnet spec, the `systemslab` skill's
  `references/jsonnet.md`).
