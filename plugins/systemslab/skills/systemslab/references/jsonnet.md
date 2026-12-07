# Jsonnet specs

Use Jsonnet when a spec needs computation: generated configs, loops over jobs,
KPI declarations, postprocessing. For a fixed set of steps with a few string
parameters, TOML (`references/specs.md`) is shorter. The shell rules in
`specs.md` (`set -xe`, stdin, exit status, keeping output) apply to Jsonnet
shell steps unchanged; the TOML interpolator rules do not, because Jsonnet
parameters are function arguments.

The `experiment-specs` guide (`read_guide`) is the format reference. The
library, `systemslab.libsonnet`, ships with the CLI.

## Shape

```jsonnet
local systemslab = import 'systemslab.libsonnet';

function(conns='16', duration='60')
  local args = { conns: systemslab.num(conns), duration: systemslab.num(duration) };
  {
    name: 'bench-c%d' % args.conns,
    jobs: {
      server: {
        host: { tags: ['<server tag>'] },
        steps: [
          systemslab.bash('./server --port 7000 > server.log 2>&1', background=true,
                          label='start server'),
          systemslab.bash(|||
            for i in $(seq 1 60); do
              (exec 3<>/dev/tcp/127.0.0.1/7000) 2>/dev/null && exit 0
              sleep 1
            done
            tail -50 server.log; exit 1
          |||, label='wait until the server accepts connections'),
          systemslab.barrier('server-ready'),
          systemslab.barrier('done'),
        ],
      },
      client: {
        host: { tags: ['<client tag>'] },
        steps: [
          systemslab.barrier('server-ready'),
          systemslab.bash('./client --target $SERVER_ADDR:7000 -c %d -d %d | tee out.txt'
                          % [args.conns, args.duration], label='run client'),
          systemslab.upload_artifact('out.txt'),
          systemslab.barrier('done'),
        ],
      },
    },
  }
```

Submit with `systemslab submit spec.jsonnet -p conns=32`. `systemslab
evaluate spec.jsonnet -p conns=32` prints the JSON it produces.

A packaged CLI finds `systemslab.libsonnet` in its `share/systemslab`
directory. When `import 'systemslab.libsonnet'` fails with "no match locally
or in the Jsonnet library paths", the CLI was not installed from a package:
pass `--jpath <directory holding systemslab.libsonnet>`, or set `jpath` in
the CLI config.

## Helpers

| Helper | Emits |
| --- | --- |
| `bash(command, id, background, cgroup, label)` | `systemslab/shell` with bash |
| `shell(shell, command, id, background, cgroup, label)` | `systemslab/shell` with another shell |
| `barrier(name, timeout, id, label)` | `systemslab/barrier` |
| `upload_artifact(path, name, id, tags, label)` | `systemslab/upload-artifact` |
| `write_file(path, content, id, label)` | `systemslab/write-file` |
| `start_metrics(name, source, interval, metadata, tags, id, label)`, `stop_metrics(name, id, label)` | a named metrics window (the `systemslab-metrics` skill) |
| `num(v)`, `bool(v)` | normalise a parameter |
| `placement.cluster()` | top-level `placement`: every job's EC2 instance in one cluster placement group. Every job must then name exactly one virtual tag, all in one availability zone; EC2 only |
| `kpi.query(...)`, `kpi.result(...)`, `kpi.rpc_perf()`, `kpi.llm_perf()`, `kpi.llm_bench()` | KPI declarations |

There is no helper for `systemslab/download-artifact`; write the step as an
object, with its arguments under `with` (Jsonnet does not accept them
inline): `{ uses: 'systemslab/download-artifact', label: 'fetch build', with:
{ name: 'app.tgz', path: 'app.tgz' } }`.

## Parameters

- The CLI guesses a `-p` value's type: `-p n=4` arrives as a number,
  `-p n:string=4` as a string. Pass every parameter through `systemslab.num()`
  or `systemslab.bool()`; `std.parseInt` fails when the value is already a
  number.
- Unlike TOML, a parameter can set numeric and boolean fields, such as
  `replicate` and a barrier `timeout`.
- Put the parameters that distinguish arms in the experiment `name`, so the
  experiment list and `sl-collect` (which falls back to the name for a label)
  show them.

## Generating files

- `std.manifestTomlEx(obj, '')`, `std.manifestJsonEx(obj, '  ')` and
  `std.manifestYamlDoc(obj)` turn a Jsonnet object into a config file for
  `write_file`. A value only known at run time (`$SERVER_ADDR`) has to be
  substituted by a shell step afterwards.
- `importstr 'file'` embeds a file next to the spec. The spec carries the
  file's content, so a large file belongs in a context artifact instead.
- `|||` text blocks keep a script readable; Jsonnet does not interpret `$` or
  `{` inside them.

## Replicas

`replicate: N` makes N copies of a job, named by index. Each copy gets
`$<JOB><INDEX>_ADDR` for its peers (`$WORKER1_ADDR`); the unindexed name is
copy 0. A barrier waits for every copy of every job that names it.

## KPIs and postprocessing

The server has built-in KPIs for rpc-perf, cachecannon, crucible-benchmark,
llm-perf and llm-bench. Any other benchmark can declare its own: write
the results as JSON, upload them with the tag `systemslab/results`, and
declare a KPI per field:

```jsonnet
steps: [
  systemslab.bash('./bench --json > result.json', label='run benchmark'),
  systemslab.upload_artifact('result.json', tags=['systemslab/results']),
],
// top level, beside `jobs`:
kpis: [
  systemslab.kpi.result('Throughput', 'gib_per_sec', 'datarate', scale=1073741824),
  systemslab.kpi.result('p99 latency', 'latency_p99_ns', 'time'),
],
```

- Nested JSON keys join with `_` (`lat.p99_ns` becomes `lat_p99_ns`).
- `unit` is one of `time` (nanoseconds), `bytes`, `bitrate`, `datarate`,
  `percentage` (a fraction), `frequency`, `count`, `rate`.
- `kpi.query(name, query, unit, reduce, phase)` takes any PromQL; `reduce` is
  `mean` (default), `max`, `min` or `last`.
- `postprocessing` controls how recordings are converted:

```jsonnet
postprocessing: {
  compression_level: 8,    // 0-9, default 8
  tolerance: 200000000,    // nanoseconds, default 200 ms
  max_row_count: 1000,
  groupings: { group_name: ['metric1', 'metric2'] },
  system: {                // the rezolus recording
    drop_histograms: false,
    filter_filename: 'rezolus.parquet',
    filter_tag: 'some-tag',
  },
  service: {               // the workload's own metrics file
    drop_histograms: false,
    filter_filename: 'output.json',
    filter_tag: 'service-tag',
    pq_conversion: 'sysbench_csv',  // or 'sysbench_json'
  },
},
```

KPIs show up in the web UI's tables. They do not replace a result line the
run prints itself; keep both when a script reads the results.

## Mistakes seen in practice

- A generator script that prints `{"experiment": {...}}` instead of the
  experiment object is rejected with "unknown field `experiment`".
- `metadata` is stored but not shown or interpreted. Describe the study in
  the context description.
- Setting every step `background` ends the job immediately; the last step
  must block.
- An `external: true` job is not scheduled by SystemsLab; do not mix one into
  an experiment unless something outside SystemsLab runs it.
