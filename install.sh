#!/usr/bin/env bash
# The two steps of the action that need a shell: `plan` decides what to install and checks the
# request, `install` downloads, checks the sha256, unpacks and puts Rattle on the path.
# Every input arrives in an environment variable. None is ever put into a command line by the
# workflow, and each is checked before it is used.
# shellcheck disable=SC2153  # ASSET, PLATFORM, VERSION come from the environment of the install step
set -euo pipefail

BASE="https://github.com/rattle-foundation/rattle/releases/download"
# A Windows runner gives its temporary folder with backslashes. Slashes work in Bash and in Windows.
TEMP_DIR=${RUNNER_TEMP//\\//}

# What a person typed is shown only after everything but a few safe characters is replaced, so that
# an input cannot write a workflow command (`::`) into the log.
safe() {
  local s=${1:0:60}
  printf '%s' "${s//[^A-Za-z0-9._+-]/?}"
}

die() {
  echo "::error title=setup-rattle::$*"
  exit 1
}

known_versions() {
  local v seen=" " out=""
  while IFS=$'\t' read -r v _; do
    if [[ -z $v || $v == \#* ]]; then continue; fi
    if [[ $seen != *" $v "* ]]; then
      seen+="$v "
      out+="${out:+, }$v"
    fi
  done <"$ACTION_PATH/versions.tsv"
  printf '%s' "$out"
}

plan() {
  local version=${INPUT_VERSION#v}
  if ! [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?$ ]]; then
    die "version '$(safe "$INPUT_VERSION")' is not a release name. Write it as 0.1.0-preview.1."
  fi

  local platform
  case "${RUNNER_OS:-}:${RUNNER_ARCH:-}" in
    Linux:X64) platform=linux ;;
    Windows:X64) platform=windows ;;
    *) die "Rattle has packages for x86-64 Linux and x86-64 Windows only, and this runner is ${RUNNER_OS:-unknown} ${RUNNER_ARCH:-unknown}. Use ubuntu-latest or windows-latest." ;;
  esac

  local given=${INPUT_SHA256,,}
  if [[ -n $given ]] && ! [[ $given =~ ^[0-9a-f]{64}$ ]]; then
    die "sha256 must be 64 hexadecimal digits."
  fi

  local v p a s asset="" pinned=""
  while IFS=$'\t' read -r v p a s _; do
    if [[ -z $v || $v == \#* ]]; then continue; fi
    if [[ $v == "$version" && $p == "$platform" ]]; then
      asset=$a
      pinned=$s
    fi
  done <"$ACTION_PATH/versions.tsv"

  local sum known=false
  if [[ -n $pinned ]]; then
    known=true
    if [[ -n $given && $given != "$pinned" ]]; then
      die "The sha256 you gave for $version is not the one that this action has for it. Nothing was downloaded."
    fi
    sum=$pinned
  else
    if [[ -z $given ]]; then
      die "This action does not know the release $version for $platform, so it has no sum to check it with. It knows: $(known_versions). To install another release, pass the sha256 of its archive as 'sha256', taken from a place you trust."
    fi
    sum=$given
    if [[ $platform == windows ]]; then
      asset=rattle-x86_64-windows.zip
    else
      # An archive that is not in the table: the file's own checksum decides, so the name may be tried.
      local name
      for name in rattle-x86_64-linux.tar.xz rattle-x86_64-linux.tar.gz; do
        if curl --silent --head --fail --location --proto '=https' --proto-redir '=https' --output /dev/null "$BASE/v$version/$name"; then
          asset=$name
          break
        fi
      done
      if [[ -z $asset ]]; then
        die "The release v$version has no Linux package that this action can read."
      fi
    fi
  fi

  local dir="$TEMP_DIR/setup-rattle"
  {
    echo "version=$version"
    echo "platform=$platform"
    echo "asset=$asset"
    echo "sha256=$sum"
    echo "known=$known"
    echo "url=$BASE/v$version/$asset"
    echo "download-dir=$dir/download"
    echo "key=setup-rattle-1-$platform-$version-${sum:0:16}"
  } >>"$GITHUB_OUTPUT"
}

sha_of() {
  local out
  out=$(sha256sum "$1")
  printf '%s' "${out%% *}"
}

install() {
  local start=$SECONDS
  if [[ $PLATFORM == linux ]]; then
    # cargo-rattle is a Python script. Say so before 640 MB are downloaded, and not in a traceback.
    local py
    if ! py=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2]); sys.exit(1 if sys.version_info < (3, 11) else 0)' 2>/dev/null); then
      die "cargo-rattle needs Python 3.11 or newer, and python3 on this runner is ${py:-missing}. ubuntu-latest and ubuntu-24.04 have a new enough one. On ubuntu-22.04, put actions/setup-python before this step."
    fi
  fi
  local dl="$TEMP_DIR/setup-rattle/download"
  local dest="$TEMP_DIR/setup-rattle/unpacked"
  local archive="$dl/$ASSET"
  mkdir -p "$dl" "$dest"

  local from="downloaded" t0=$SECONDS
  if [[ -f $archive ]]; then
    # From the cache. It is checked like a fresh download: a cache is not trusted.
    if [[ $(sha_of "$archive") == "$SHA256" ]]; then
      from="restored from the cache"
    else
      echo "::warning title=setup-rattle::The cached archive did not match its sum, so it was thrown away and downloaded again."
      rm -f "$archive"
    fi
  fi
  if [[ ! -f $archive ]]; then
    curl --fail --silent --show-error --location --retry 5 --retry-delay 3 --retry-all-errors \
      --proto '=https' --proto-redir '=https' --tlsv1.2 --output "$archive.part" "$URL" ||
      die "Could not download $URL."
    local got
    got=$(sha_of "$archive.part")
    if [[ $got != "$SHA256" ]]; then
      rm -f "$archive.part"
      die "The sha256 of $ASSET is $got, and it has to be $SHA256. The file was thrown away and nothing was installed."
    fi
    mv "$archive.part" "$archive"
  fi
  local t_fetch=$((SECONDS - t0))

  t0=$SECONDS
  if [[ $PLATFORM == windows ]]; then
    local tar_exe
    tar_exe="$(cygpath -u "${SYSTEMROOT:-C:\\Windows}")/System32/tar.exe"
    "$tar_exe" -xf "$(cygpath -w "$archive")" -C "$(cygpath -w "$dest")"
  else
    tar -xf "$archive" -C "$dest" --no-same-owner
  fi
  local t_unpack=$((SECONDS - t0))

  local root="$dest/rattle-x86_64-$PLATFORM"
  if [[ ! -f $root/VERSION ]]; then
    die "The archive has no rattle-x86_64-$PLATFORM/VERSION, so it is not a Rattle package."
  fi
  local line1 line2 got_version commit
  {
    IFS= read -r line1
    IFS= read -r line2
  } <"$root/VERSION" || true
  got_version=${line1#version }
  commit=${line2#commit }
  if [[ $got_version != "$VERSION" ]]; then
    die "The package says it is $(safe "$got_version"), and $VERSION was asked for."
  fi
  if ! [[ $commit =~ ^[0-9a-f]{40}$ ]]; then
    commit=unknown
  fi

  local on_path=$root
  if [[ $PLATFORM == windows ]]; then
    on_path=$(cygpath -w "$root")
  fi
  echo "$on_path" >>"$GITHUB_PATH"

  # The same program the workflow will start; it needs Python 3.11 or newer.
  local runner="$root/cargo-rattle"
  if [[ $PLATFORM == windows ]]; then
    runner="$root/cargo-rattle.exe"
  fi
  local said
  if ! said=$(PATH="$root:$PATH" "$runner" --version 2>&1); then
    echo "$said"
    die "cargo-rattle did not start: $(safe "$said"). It is a Python script and needs Python 3.11 or newer; ubuntu-latest has it, ubuntu-22.04 does not."
  fi

  local can_prove=true
  if [[ $PLATFORM == windows ]]; then
    can_prove=false
    echo "::warning title=Rattle cannot prove on Windows::This package builds and runs Rattle programs, and it proves nothing: the compiler has no model of Windows yet. cargo-rattle prove will stop here. Prove on an Ubuntu runner."
  fi

  local total=$((SECONDS - start))
  {
    echo "version=$VERSION"
    echo "commit=$commit"
    echo "sha256=$SHA256"
    echo "path=$on_path"
    echo "can-prove=$can_prove"
    echo "installed=Rattle $VERSION (commit ${commit:0:12}) for $PLATFORM, sha256 ${SHA256:0:16}..., $from"
  } >>"$GITHUB_OUTPUT"

  echo "Rattle $VERSION, commit $commit, $PLATFORM"
  echo "sha256 $SHA256 (checked)"
  echo "$said"
  echo "archive $from in ${t_fetch}s, unpacked in ${t_unpack}s, ${total}s in all"

  if [[ ${SUMMARY:-true} == true && -n ${GITHUB_STEP_SUMMARY:-} ]]; then
    {
      echo "### Rattle $VERSION installed"
      echo
      echo "| | |"
      echo "|---|---|"
      echo "| Commit | \`${commit:0:12}\` |"
      echo "| Package | \`$ASSET\`, sha256 \`${SHA256:0:16}...\` checked |"
      echo "| Archive | $from |"
      echo "| Time | ${total} s (fetch ${t_fetch} s, unpack ${t_unpack} s) |"
      if [[ $can_prove == true ]]; then
        echo "| Can prove | yes |"
      else
        echo "| Can prove | **no**: this package builds and runs programs on Windows and proves nothing. Prove on Ubuntu. |"
      fi
    } >>"$GITHUB_STEP_SUMMARY"
  fi
}

case "${1:-}" in
  plan) plan ;;
  install) install ;;
  *) die "unknown step '$(safe "${1:-}")'" ;;
esac
