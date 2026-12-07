# Writing a spec that runs the first time

A TOML spec is parsed as TOML, then its `{NAME}` references are substituted,
then each shell step is piped to bash. A mistake in one layer often shows
up as an error from the next. The `experiment-specs`
guide (`read_guide`) is the reference for the format; this file covers what
goes wrong.

Check every spec with `sl-preflight` (or at least `systemslab evaluate spec
-p ...`) before submitting it. `evaluate` shows exactly what each step will
receive, which settles most questions about keys and substitution in one
command.

## TOML first: parameters are strings

`[params]` and `[matrix]` values are strings, and substitution happens after
TOML parsing. A reference in a position that needs a number or a boolean is
not valid TOML, and the spec fails to parse:

```toml
timeout = {BARRIER_TIMEOUT}      # TOML parse error: invalid literal string
timeout = 3600                   # write the literal
```

A barrier `timeout`, a numeric argument of an instance action, or a boolean
cannot be a parameter. Write the literal, or generate one spec per value.

`-p` values are spliced into the text unquoted. A value with spaces, quotes or
shell metacharacters changes the shell it lands in, so validate values in the
script that submits them.

Use `'''` literal strings for shell. Inside `"""`, backslashes are TOML
escapes (`\n` becomes a newline before bash sees it), and an invalid escape
fails the parse.

## The interpolator passes `{{` through

`{NAME}` and `${NAME}` are replaced when `NAME` is a declared parameter. Any
other name is left alone, so `$HOME` and `${HOSTNAME}` reach the shell intact.
There is no escape: `{{` reaches the shell as `{{`.

```sh
echo "${{USED}} bytes"     # bash: bad substitution
echo "$USED bytes"         # fine
awk '{{print $4}}'         # works only because awk accepts a nested block
```

Declaring a parameter whose name the shell also uses (`a`, `n`, `HOST`)
silently captures every `${a}` in the script. Give parameters distinct
upper-case names. To ship a script or patch that contains `{`, embed it
base64-encoded and decode it in the step.

## Step keys

Five keys belong to the step itself: `uses` (alias `type`), `label`, `id`,
`background` and `with`. Every other key is an argument to the action,
whether it is written inline or under `with`.

- Name a step with `label`. `name` is a real argument: the barrier's name for
  `systemslab/barrier`, and the artifact's name for
  `systemslab/upload-artifact`. A descriptive `name` on an upload step renames
  the artifact, and a later step or script that looks for the file's own name
  will not find it.
- `systemslab/shell` takes `run` (`command` is an alias), `shell` and
  `cgroup`.
- `upload_artifact` and `write_file` are deprecated spellings of
  `systemslab/upload-artifact` and `systemslab/write-file`.
- `uses`, `id`, `label` and `background` belong on the step. The server
  refuses them inside `with`.
- Writing arguments inline, beside `uses`, works in TOML only. Jsonnet, JSON
  and YAML steps put every argument under `with`.
- `systemslab submit` takes the experiment document itself. A generator that
  prints `{"experiment": {...}}` is rejected with "unknown field
  `experiment`"; emit the inner object.
- `submit` chooses the parser from the file extension. Give generated specs a
  `.toml`, `.jsonnet`, `.json` or `.yaml` name.

## The shell: `set -xe`, on stdin

A shell step's script is piped to `bash` after `set -xe` when `shell` is
unset or exactly `"bash"`; `shell = "/bin/bash"` gets neither option. Two
consequences:

1. Any non-zero command ends the step, including commands whose non-zero
   status is not an error (`grep` with no match, `diff` with a difference,
   `smartctl` reporting a past threshold). A step that computes its own
   verdict needs `set +e` before the work.
2. A command that reads stdin (`ssh`, `read`, `blkparse -i -`, some
   installers) consumes the rest of the script as its input, and the step
   ends early with no error. Redirect stdin: `ssh host cmd </dev/null`.

`[ "$ok" = yes ] && REUSE=yes` as the last command of a step, function,
subshell or piped group fails the step when `ok` is not `yes`. Use
`if [ "$ok" = yes ]; then REUSE=yes; fi`.

Inside a pipeline or `{ ...; } | tee`, `$$` is the parent shell's pid, not the
group's. Use `$BASHPID` where the current process matters (`prlimit --pid`).

Each step is its own shell. Nothing survives between steps except files, so
write a resolved value to a file in one step and read it in the next.

## Keep the output whether or not the work passed

No step runs after a failed step, so an upload after a failing step never
runs and the files are deleted with the job's working directory. When the
output matters either way:

```toml
[[jobs.steps]]
uses = "systemslab/shell"
label = "work"
run = '''
set +e
mkdir -p out
echo 1 > out/status                  # pessimistic until the work reports
{ ./run-benchmark; echo $? > out/status; } 2>&1 | tee out/work.log
tar czf out.tgz out
exit 0
'''

[[jobs.steps]]
uses = "systemslab/upload-artifact"
label = "upload results"
path = "out.tgz"

[[jobs.steps]]
uses = "systemslab/shell"
label = "re-raise the work's status"
run = 'rc=$(cat out/status); echo "work exited $rc"; exit "$rc"'
```

Without the last step the `exit 0` makes the experiment report success
whatever the work found. Wrap long work in `timeout --kill-after=60 <secs>` so
a hung run ends with status 124 or 137 and still reaches its uploads, instead
of holding the host until the server's job timeout. Use distinct exit codes
for "the harness failed" and "the measurement was rejected" when a reader
needs to tell them apart.

## Getting a local file into a run

Upload to the context before submitting, and fetch it in the spec:

```sh
CTX=$(systemslab context new --name <name> --description-file desc.md \
      --output-format short)
systemslab artifact upload ./app.tgz --context "$CTX"
systemslab submit spec.toml --context "$CTX"
```

```toml
[[jobs.steps]]
uses = "systemslab/download-artifact"
label = "fetch the build"
name = "app.tgz"
path = "app.tgz"
```

- The download searches the experiment first, then the contexts it is
  attached to. It needs exactly one artifact with that name in scope, so two
  uploads of the same name are an error rather than newest-wins. Put a
  version or hash in the name (`src-<sha12>.tgz`), and include matrix values
  in artifact names a job uploads.
- `path` must be in a directory that exists.
- Never upload an input after `submit`: the job may already be running.
- `submit` attaches the spec file to the experiment. A TOML matrix submit
  attaches it to the context instead, as `<name>.<hash>.<ext>`. Do not give a
  staged input the same name as the spec file.
- Code that is not pushed: `git archive HEAD` of a committed tree
  (`sl-study new --src`), or a patch against a commit the remote has, base64
  encoded in a parameter. Prove the job built what you meant: print the
  commit and a hash of the binary in the log.

## The hosts are not one distribution

Assume nothing optional is installed. Tools such as `nc`, `git`, `unzip` and
`sudo`, and package paths such as JVM locations, differ between images.

```sh
(exec 3<>/dev/tcp/HOST/PORT) 2>/dev/null   # instead of nc -z
grep -q " $MNT " /proc/mounts               # instead of mountpoint -q
```

Attempt an install rather than probing for one: a probe that quietly answers
"no" looks the same as a host that lacks the package. Run `apt-get update`
before installing on a host that has been up a while; a stale index fails
with held or missing packages. A host that is reused between jobs keeps its
page cache, files outside the job directory, and any process a previous job
left behind. Start a measurement by checking for leftover processes and ports
and resetting the state it depends on.

## Destructive steps

`blkdiscard`, `mkfs` and `umount` run unattended against a device path. Device
names can change between boots, so select the device by model or serial
(`lsblk -dno NAME,MODEL,SERIAL`), check it is not mounted and not the root
disk, and refuse otherwise. One job per host prevents concurrent access; it
does not stop a later run from destroying an earlier one's data.

## Progress in the job log

The job log is what a person watching the run sees. A long benchmark that
writes only to its own file, or a server whose log floods stdout, makes a
healthy run look stuck. Print one line per phase or per completed arm, with a
UTC timestamp (`echo "-- arm $arm start $(date -u +%FT%TZ)"`), and send noisy
server output to a file that is uploaded at the end. The timestamps also let
a reader cut the job's metrics recording into phases.

## Test uncommitted work without pushing

The job clones the remote, so take the diff against a commit the remote has:
the merge-base with the branch the job clones (`origin/main` below), not
`HEAD`, whenever there are unpushed commits. `git diff` alone leaves out new
files, so add a new-file diff for each untracked file. `--binary` keeps
binary files in the patch:

```sh
base=$(git merge-base HEAD origin/main)     # the commit the job checks out
{
  git diff --binary "$base"
  git ls-files --others --exclude-standard | while read -r f; do
    git diff --binary --no-index /dev/null "$f" || true
  done
} > /tmp/x.patch
base64 < /tmp/x.patch | tr -d '\n' > /tmp/x.b64   # one line, no braces
```

Pass the base64 text as a parameter (or embed it with a generator script),
and in the job:

```sh
set +e
echo 1 > status
{
  git clone -q https://github.com/ORG/REPO src && cd src || { echo "CLONE FAILED"; exit 1; }
  git checkout -q "{BASE}" || { echo "CHECKOUT FAILED"; exit 1; }
  set +x   # keep the base64 text out of the log
  echo "{PATCH_B64}" | base64 -d > ../x.patch || { echo "PATCH DID NOT DECODE"; exit 1; }
  set -x
  git apply --stat ../x.patch
  git apply ../x.patch || { echo "PATCH DID NOT APPLY"; exit 1; }
  ./run-tests; echo $? > ../status
} 2>&1 | tee work.log
exit 0
```

The pipe to `tee` runs the group in a subshell, so an `exit 1` inside it
ends the group and not the step, and `status` keeps the 1 written before the
group. `set +e` lets `./run-tests` fail without ending the group, so its exit
code reaches `../status`. Every command that a later one depends on carries
its own `|| { ...; exit 1; }`, or the tests run on the unpatched base and
pass. Keep the generated spec outside the checkout, or it becomes part of the
next patch. A large patch belongs in a context artifact rather than a
parameter.

## Make a syscall fail without changing the host

To exercise an EPERM or seccomp path in one process, rather than by sysctl:

```sh
sudo systemd-run --uid="$(id -u)" --gid="$(id -g)" --pipe --wait --same-dir \
  -p SystemCallFilter=~io_uring_setup -p SystemCallErrorNumber=EPERM \
  "$PWD/path/to/binary"
```

This needs `sudo`; `--uid` and `--gid` keep the binary running as the job's
user, so the files it writes stay removable by later steps. The unit does
not inherit the job's environment; pass what the binary needs with
`-E NAME=value`. The runner runs jobs as a system service user, which
usually has no user systemd manager, so `systemd-run --user` fails there
("Failed to connect to bus") unless that user has lingering enabled and
`XDG_RUNTIME_DIR` set. Neither form has been tested on a SystemsLab host.
Before relying on it, run a one-step job with the command and check its
output.

## Install without root

Where `sudo` is not available, unpack a package instead of installing it:
`apt-get download <pkg> && dpkg-deb -x <pkg>_*.deb ./root`, or
`dnf download <pkg> && mkdir -p root && (cd root && rpm2cpio ../<pkg>-*.rpm |
cpio -idm)`. Then put `./root/usr/bin` on `PATH`. None of these fetches
dependencies; a binary that needs a library from another unpacked package
also needs `LD_LIBRARY_PATH` set to the unpacked library directory:
`$PWD/root/usr/lib/<triplet>` for a .deb, `$PWD/root/usr/lib64` for an
rpm.
