# Restore the retained WSL environment on another computer

Preserve the WSL distribution that holds the retained Q39 and Q43 compiler objects,
sealed inputs, helpers, installed libraries, switches and logs. On the current host,
use the recovered distribution listed below. Back up the corresponding Windows
contained-compiler checkout separately.

## Current host status

As of **2026-11-29**, ARM64 `Ubuntu-26.04` is the default WSL2 distribution.
The project uses Python 3.15 from `/usr/local/bin/python3`, [pinned uv](pyproject.toml),
and native C/C++ tools.
The [reviewed opam client](vos/opam_client.py), the
[pinned solver](vos/env.py#z3_install) and the locked [Sail and Rocq switches](opam/README.md)
are installed. `python tools/run.py provision --check --only gate` passes, and
`python tools/run.py model lane` dispatches from Windows and reports native ext4
build and log roots.

`VerifiedOS-Restored` is registered as a separate ARM64 WSL2 distribution at
`C:\Users\symbi\WSL-Recovered-20261124\VerifiedOS-Restored\ext4.vhdx`.
The copy matched the SHA-256 of the source image on `D:` before registration.
Read-only inspection found both sealed Q39 VM compilation candidates, the Q43
controller receipt and cache index, installed opam switches, and build logs.
The recovered compiler binaries, source archives, locks, seals and Q43 metadata
match the [compilation catalog and index bundle](../docs/implementation/contracts/contained-compiler-reuse.md#retained-incomplete-compilation).

The recovered private compiler checkout is at
`C:\Users\symbi\WSL-Recovered-20261124\verifiedos-cheri-compcert`. Its Git
object store contains the recorded validator commit. Reuse requires validation
of the sealed inputs, libraries, helpers and their historical path bindings.
Interrupted audits have no resumable checkpoint.

The original three-root Sail census controls and readings remain unavailable.
Full native Sail census generation, validation and replay remain
[GitHub-hosted Actions work](../docs/implementation/contracts/sail-support-census.md#hosted-only-execution).

## Restore procedure for another computer

Run the commands below in PowerShell. Use `wsl --list --verbose` to find the
distribution that contains the artifacts. Set `$oldDistro` to that name and
`$newDistro` to the installed distribution on the new computer. Set `$transfer`
to the transfer directory on each computer and adjust `/mnt/e` for the same
drive in WSL. Finish active builds and close applications using the old
distribution before exporting it. Keep transfer archives and private compiler
data outside the public Git index.

## 1. Export on the old computer

[Microsoft's WSL command reference](https://learn.microsoft.com/en-us/windows/wsl/reference)
documents distribution export, import, termination and default selection.

```powershell
wsl --list --verbose
$oldDistro = 'Ubuntu'
$transfer = 'E:\VerifiedOS-transfer'
New-Item -ItemType Directory -Force -Path $transfer | Out-Null

$oldArchitecture = wsl --distribution $oldDistro --user root -- uname -m
if ($LASTEXITCODE -ne 0 -or -not $oldArchitecture) {
    throw 'Could not read the old architecture'
}
$oldArchitecture | Set-Content -Encoding ascii -LiteralPath "$transfer\architecture.txt" -ErrorAction Stop

wsl --terminate $oldDistro
if ($LASTEXITCODE -ne 0) { throw 'Could not stop the old distribution' }
wsl --export $oldDistro "$transfer\Ubuntu.tar"
if ($LASTEXITCODE -ne 0) { throw 'WSL export failed' }

(Get-FileHash -Algorithm SHA256 -LiteralPath "$transfer\Ubuntu.tar").Hash |
    Set-Content -Encoding ascii -LiteralPath "$transfer\Ubuntu.tar.sha256"
```

The export preserves the Linux filesystem, including `/root/build`,
`/root/.opam`, `/root/logs`, caches, home directories and `/etc` configuration.
It does not preserve running processes or resume an interrupted kernel audit.

Copy the two Windows repositories, including their hidden `.git`, worktrees and
ignored retained outputs. These commands copy into new transfer directories;
they do not mirror deletions. Robocopy exit codes below 8 indicate success.
Set `$compilerSource` to the checkout that corresponds to the retained inputs.

```powershell
$oldRepos = 'C:\Users\symbi\source\repos'
$compilerSource = Join-Path $oldRepos 'verifiedos-cheri-compcert'
$repositories = @{
    'verifiedos-cheri-compcert' = $compilerSource
    'VerifiedOS' = Join-Path $oldRepos 'VerifiedOS'
}
foreach ($repoName in $repositories.Keys) {
    $source = $repositories[$repoName]
    if (-not (Test-Path -LiteralPath $source -PathType Container)) {
        throw "Missing repository: $source"
    }
    robocopy $source "$transfer\WindowsRepos\$repoName" /E /COPY:DAT /DCOPY:DAT /XJ /R:2 /W:2
    if ($LASTEXITCODE -ge 8) { throw "Repository copy failed: $repoName" }
}
if (Test-Path -LiteralPath "$env:USERPROFILE\.wslconfig") {
    Copy-Item -LiteralPath "$env:USERPROFILE\.wslconfig" -Destination "$transfer\old.wslconfig"
}
```

Keep the old computer and its original directories until restoration is checked.
The saved `.wslconfig` is for comparison; its memory, processor and disk settings
may need adjustment for the new laptop. Junction targets excluded by `/XJ` need
their own backup if either repository uses them.

## 2. Check the transfer and architecture on the new computer

The example verifies the tar export. For an offline VHDX backup, verify the
transferred VHDX against its recorded SHA-256 and use its recorded architecture.

```powershell
$transfer = 'E:\VerifiedOS-transfer'
$expected = (Get-Content -LiteralPath "$transfer\Ubuntu.tar.sha256" -Raw -ErrorAction Stop).Trim()
$archiveHash = (Get-FileHash -Algorithm SHA256 -LiteralPath "$transfer\Ubuntu.tar" -ErrorAction Stop).Hash
if ($archiveHash -ne $expected) {
    throw 'The transferred WSL archive hash differs'
}
$oldArchitecture = (Get-Content -LiteralPath "$transfer\architecture.txt" -Raw -ErrorAction Stop).Trim()
```

Compare the saved architecture with the installed guest that would receive the
snapshot. Set `$oldArchitecture` from the VHDX backup record if using that route.

```powershell
wsl --list --verbose
$newDistro = 'Ubuntu'
$newArchitecture = wsl --distribution $newDistro --user root -- uname -m
if ($LASTEXITCODE -ne 0 -or -not $newArchitecture -or -not $oldArchitecture) {
    throw 'Both architectures are required to choose a restore route'
}
"Saved distribution: $oldArchitecture. New distribution: $newArchitecture."
```

If both distributions report the same architecture, use the whole-distribution
restore. If the architectures differ, use the separate archive extraction and
rebuild the tools for the new architecture.

## 3a. Matching architectures: restore the whole distribution

Import under a fresh name and directory. This keeps the new laptop's existing
Ubuntu distribution available. Imported distributions can be addressed explicitly
with `--distribution` and `--user root`; see
[Microsoft's custom-distribution guide](https://learn.microsoft.com/en-us/windows/wsl/use-custom-distro).

```powershell
wsl --import VerifiedOS-Restored C:\WSL\VerifiedOS-Restored "$transfer\Ubuntu.tar" --version 2
if ($LASTEXITCODE -ne 0) { throw 'WSL import failed' }
```

For a verified offline `ext4.vhdx` backup, use the VHDX import command.

```powershell
wsl --import VerifiedOS-Restored C:\WSL\VerifiedOS-Restored "$transfer\ext4.vhdx" --vhd
if ($LASTEXITCODE -ne 0) { throw 'WSL import failed' }
```

After the import, check the restored paths before selecting the distribution
for the repository dispatcher, which invokes the default distribution as root.

```powershell
wsl --distribution VerifiedOS-Restored --user root -- ls -ld /root/build /root/.opam /root/logs
if ($LASTEXITCODE -ne 0) { throw 'Expected retained paths are missing' }
wsl --set-default VerifiedOS-Restored
if ($LASTEXITCODE -ne 0) { throw 'Could not set the WSL default' }
```

## 3b. Different architectures: retain old files separately

Keep the new distribution and extract the old export into a fresh directory
inside it. Use the `$newDistro` whose architecture you checked in the previous step.

```powershell
wsl --distribution $newDistro --user root -- mkdir /root/old-wsl-snapshot
if ($LASTEXITCODE -ne 0) { throw 'Use a fresh snapshot directory' }
wsl --distribution $newDistro --user root -- tar --numeric-owner --same-permissions -xpf /mnt/e/VerifiedOS-transfer/Ubuntu.tar -C /root/old-wsl-snapshot
if ($LASTEXITCODE -ne 0) { throw 'Snapshot extraction failed' }
wsl --distribution $newDistro --user root -- ls -ld /root/old-wsl-snapshot/root/build /root/old-wsl-snapshot/root/.opam /root/old-wsl-snapshot/root/logs
if ($LASTEXITCODE -ne 0) { throw 'Expected retained paths are missing' }
```

Use the tar export for this route and adjust `/mnt/e/VerifiedOS-transfer/Ubuntu.tar`
when the transfer drive differs.
Keep the old `/usr`, `/lib`, `/bin` and opam switches inside the archive
directory. Retain the tar as the original backup. Rebuild the pinned toolchains for
the new architecture and regenerate compiled outputs whose identities change.
Historical seals bind the original paths and executable identities. A new Q39
qualification requires a fresh audit on validated inputs.
Use the [local switch installation guide](opam/README.md#local-switch-installation)
for the development toolchain. Cold installation evidence, full gates and other
hosted-only checks follow the [validation handoff](../AGENTS.md#tool-execution-and-validation).

## 4. Restore the private Windows source and preserve the old public checkout

Run this with the transfer drive available on the new computer. Restore the
contained compiler and its Git metadata to their original path to preserve
historical absolute-path bindings. Use fresh destinations for both copies.

```powershell
$privateRepo = 'C:\Users\symbi\source\repos\verifiedos-cheri-compcert'
if (Test-Path -LiteralPath $privateRepo) { throw 'Private destination already exists; inspect it first' }
robocopy "$transfer\WindowsRepos\verifiedos-cheri-compcert" $privateRepo /E /COPY:DAT /DCOPY:DAT /XJ /R:2 /W:2
if ($LASTEXITCODE -ge 8) { throw 'Private repository restore failed' }

$oldPublicRepo = 'C:\Users\symbi\source\repos\VerifiedOS-old-snapshot'
if (Test-Path -LiteralPath $oldPublicRepo) { throw 'Public snapshot destination already exists' }
robocopy "$transfer\WindowsRepos\VerifiedOS" $oldPublicRepo /E /COPY:DAT /DCOPY:DAT /XJ /R:2 /W:2
if ($LASTEXITCODE -ge 8) { throw 'Public snapshot restore failed' }
```

Keep the current active `VerifiedOS` checkout in place. The old public snapshot
preserves ignored outputs and historical Git/worktree data for reconciliation;
its moved worktrees may still refer to their original locations. Matching WSL
architecture and paths permit a read-only validation attempt, not automatic
acceptance. Inspect the private repository's worktree locations, then use the
[retained compilation recipe](../docs/implementation/contracts/contained-compiler-reuse.md#retained-incomplete-compilation)
to revalidate exact input bytes before starting another qualification. Original
interrupted audit receipts retain their failed verdicts.
