#!/usr/bin/env bash
# Runs `cargo-rattle prove` in WORKING_DIRECTORY, writes the job summary and the annotations, and
# ends with the status of the proof: 0 only for a proof that says `Proved`.
set -uo pipefail

cd "$WORKING_DIRECTORY" || {
  echo "::error title=Rattle::The working directory does not exist."
  exit 2
}

temp=${RUNNER_TEMP//\\//}
log="$temp/rattle-prove.log"
tool=cargo-rattle
python=python3
if [[ ${RUNNER_OS:-} == Windows ]]; then
  tool=cargo-rattle.exe
  python=python
fi

# `prove` quotes lines of the code it checks, and GitHub reads `::name::` and `##[name]` in a step's
# output as commands. They are switched off while it prints, until a word that the code cannot know.
token=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
if [[ ${#token} -ne 32 ]]; then
  echo "::error title=Rattle::Could not make a random token."
  exit 2
fi
# The empty line first: the command counts only at the start of a line.
resume() { printf '\n::%s::\n' "$token"; }

start=$SECONDS
echo "::stop-commands::$token"
trap resume EXIT
"$tool" prove 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
resume
trap - EXIT
took=$((SECONDS - start))

compiler=$("$tool" --version 2>/dev/null | head -n 1)
RATTLE_SUMMARY_COMPILER=$compiler "$python" -I "$ACTION_PATH/summary.py" "$log" "$status" "$took"
verdict=$?
if [[ -n ${GITHUB_STEP_SUMMARY:-} && -f $GITHUB_STEP_SUMMARY ]]; then
  echo "The job summary is $(wc -c <"$GITHUB_STEP_SUMMARY" | tr -d ' ') bytes long."
fi

if [[ $status -eq 0 && $verdict -eq 0 ]]; then
  echo "result=proved" >>"$GITHUB_OUTPUT"
else
  echo "result=not-proved" >>"$GITHUB_OUTPUT"
fi
echo "seconds=$took" >>"$GITHUB_OUTPUT"

if [[ $status -ne 0 ]]; then
  exit "$status"
fi
exit "$verdict"
