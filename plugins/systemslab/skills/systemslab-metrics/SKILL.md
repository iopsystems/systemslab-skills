---
name: systemslab-metrics
description: Read the system metrics SystemsLab records for every job, and profile inside a job. Find metric names and units before querying, use rate() for counters and histogram_quantile for histograms, cut a recording into the phases of a run by timestamp, take a recording offline with rezolus, use correlations only to pick candidates for a test, and capture perf profiles from a job. Use when asked why an experiment was slow, where CPU or I/O went, how two arms differ in system behaviour, when a PromQL query returns nothing or an error, when charting a run, when a window of a job needs its own recording, and when profiling code on a SystemsLab host.
---

# Metrics and profiling on SystemsLab

The runner records the host's [Rezolus](https://github.com/iopsystems/rezolus)
metrics for the whole of every job, with no step needed. Each job's recording
is an artifact tagged `systemslab/metrics`, named `metrics.rez` (rezolus 5.19
to 5.x), `metrics.dendro` (rezolus 6) or `metrics.parquet` (older). Experiment-,
job- and run-scoped queries read these recordings. The `metrics` guide
(`read_guide`) is the reference; this skill covers the order of work and what
goes wrong.

## 1. Find the name and the unit first

```sh
systemslab promql --experiment <id> --output summary '<query>'
```

The MCP tools take the same scope (`experiment`, optionally `job` and `run`,
or one `artifact`, or `start`/`end`):

1. `list_metrics`: the metric names with data in the range, with units when
   known.
2. `list_metrics_series` with a selector (`cpu_usage{state="user"}`) and a
   `limit`: the label sets of one metric.
3. `query_metrics`: the PromQL range query.

`artifact schema <artifact-id>` (MCP `artifact_schema`) lists the columns of
a parquet artifact that is not a Rezolus recording. On a large recording its
output can exceed what an agent tool result holds; prefer `list_metrics`.

- A metric name that does not exist returns an empty result and exits 0,
  exactly like a real metric with no samples. When a query returns nothing,
  check the name with `list_metrics` before concluding the workload did
  nothing.
- Counters only grow. The server refuses a bare counter (`Unsupported
  operation: cpu_usage is a counter: read it through rate()...`); wrap it in `rate()` or `irate()`.
- Time counters such as `cpu_usage` are in nanoseconds per second:
  `sum(irate(cpu_usage[5s])) / 1e9` is busy CPUs, and dividing by
  `sum(cpu_cores)` gives a 0 to 1 utilisation.
- Histograms go through `histogram_quantile(0.99, <metric>)`. Rezolus latency
  histograms are in nanoseconds.
- `--output summary` gives count, min, max, mean and standard deviation per
  series, which is the right form for an agent. `--output json` is for
  scripts; the default plots in the terminal.

## 2. Cut the recording into phases

A job's recording covers the whole job: setup, warm-up, the measured
interval, teardown. A mean over all of it hides what happened in the part
that matters.

- Have the job print a UTC timestamp at each phase boundary
  (`echo "-- measure start $(date -u +%FT%TZ)"`). Pass those times as
  `--start` and `--end` (RFC 3339) to `promql`, or as `start`/`end` to the
  MCP tools, together with the experiment.
- For a window that needs its own recording (another `interval`, or a Rezolus
  running somewhere outside the experiment), use `systemslab/start-metrics`
  and `systemslab/stop-metrics` around the phase. A recording of the host's
  own Rezolus made this way is tagged `systemslab/metrics/windowed`, so
  experiment-scoped queries do not count it twice; query it by its artifact
  id.
- `start-metrics` is not needed for the job-wide recording.

## 3. Compare arms

Run the same query scoped to each arm's experiment, over the same phase.

- Compare like with like: the same host or instance type, and the same phase
  boundaries relative to the work.
- Report the statistic that would show the effect. Unchanged mean throughput
  can hide a stall on one operation, which shows in a tail percentile or in
  the per-interval maximum. Say which statistic you used.
- Use the noise floor from the study's baseline-again arm (the
  `systemslab-study` skill). Two runs of the same arm differ in system
  metrics too.

## 4. Correlations pick candidates

`find_correlations` ranks metrics that move with a target expression, and
`analyze_correlation` measures two expressions against each other. Both run
over time series that are strongly autocorrelated: two metrics that both
ramp during warm-up correlate whatever their relationship. Use them to pick
candidates, then test a candidate:
- restrict the range to the steady phase;
- correlate rates or differences rather than levels;
- check that the candidate changes between arms in the direction the
  mechanism predicts, and stays put in a control arm.

A correlation over one run is not a cause, and should not be reported as
one.

## 5. Take a recording offline

```sh
systemslab artifact list --experiment <id> -f id -f name -f tags -H -A | grep systemslab/metrics
systemslab artifact download --artifact <artifact-id> -o job.rez
rezolus mcp describe-recording job.rez
rezolus mcp query job.rez 'sum(irate(cpu_usage[5s])) / 1e9'
rezolus view job.rez                       # web dashboard
```

To compare two arms in the dashboard, `rezolus view --help` gives the form
the installed version accepts (two files, or one combined archive with
`--baseline`/`--experiment`).

- Rezolus 5.x reads `.rez` directly. Rezolus 6 uses `.dendro` archives:
  `view` converts a `.rez` on the fly, and `rezolus recording upgrade`
  converts one for the `mcp` commands. Check `rezolus --version` and the
  command's `--help` for the input it takes.
- `rezolus mcp detect-anomalies <file> '<query>'` looks for changes in one
  series; `extract-features` summarises a recording as JSON.
- Offline analysis gives the same numbers as the server's PromQL for the
  same query and range. Use it when many queries are needed, or when the
  server is not reachable.

## 6. Profile inside a job

The recorded metrics show where the host's time went (CPU, scheduler, block
I/O, network). They do not show which functions used the CPU. For that,
profile in the job and upload the result:

```sh
set +e
apt-get install -y linux-perf 2>/dev/null || apt-get install -y linux-tools-common linux-tools-$(uname -r)
sysctl -w kernel.perf_event_paranoid=-1
./bench & pid=$!
sleep 30                                   # past warm-up; use the job's own phase marker if it has one
perf record -F 99 -g -p "$pid" -o perf.data -- sleep 30
wait "$pid"
perf report -i perf.data --stdio --no-children --percent-limit 1 > perf-report.txt
tar czf profile.tgz perf.data perf-report.txt
```

- Build the code under test with symbols and frame pointers
  (`RUSTFLAGS="-C force-frame-pointers=yes"`, `CFLAGS=-fno-omit-frame-pointer`,
  and `debug = true` or `-g` in a release profile). Without them the report
  shows addresses and truncated stacks.
- Produce `perf report` output in the job: `perf.data` needs the binary and
  kernel symbols of the host that recorded it, which are gone when the job
  ends.
- Profile a separate run, not the measured one. Sampling adds overhead, so a
  profiled run's throughput is not a result.
- The package name differs between distributions; attempt the install and
  print what was installed, rather than probing for `perf` first.
- On a GPU host, `nsys profile -o trace <cmd>` then
  `nsys export --type sqlite trace.nsys-rep` in the job gives a file that can
  be queried offline for kernel time and transfers.

## Never

- Never conclude "no activity" from an empty query before checking the
  metric name exists.
- Never average a whole-job recording when the question is about one phase.
- Never report a correlation as a cause.
- Never report the throughput of a profiled run as a result.
