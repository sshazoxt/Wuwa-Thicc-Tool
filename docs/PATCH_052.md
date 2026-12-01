# 052 — Stable Release Update System

Base: 049J GUI (`e58317e63209accaa9a916b364ad2143f483aeb5`) + approved 050B viewer. No 051/051A redesign. Extract the patch into the project root while the program is closed. It does not replace `viewer3d.py`, `launcher.ps1`, the morphology engines, or the source-version manager. No new Python dependencies.

## User workflow

- `Thicc_tool.bat` now starts `update_launcher.ps1`, a small optional release-check wrapper, then calls the existing graphical launcher. Checks before environment initialization use Windows PowerShell 5.1; unavailable network, rate limiting or no releases do not prevent normal startup. If a newer stable version exists the user is offered the update, or may continue. The existing launcher splash and its legacy branding are not redesigned.
- The application reads the root `VERSION` file for its distribution version. An asynchronous check starts near GUI startup. Help > About offers the current status, release notes, manual Check for updates, and Update now (or Open release page). A clickable update notice appears in the existing footer only when a newer version is detected. The GUI does not replace its own files while running. Update now closes the GUI and delegates installation to the launcher after the old PID exits. Save unsaved edits first.
- Install is available for extracted distributions with an initialized `.venv`. Git development checkouts (`.git` present) and uninitialized environments offer the official release page instead; never overwrite a developer's checkout automatically. Use normal Git operations for a checkout. A fresh install can initialize its environment normally and then update through About.
- The local version in this patch is `2.2.10`, matching the approved GUI baseline; patch numbers are not release numbers. Only stable `X.Y.Z` / `vX.Y.Z` tags from `sshazoxt/Wuwa-Thicc-Tool/releases/latest` are considered. No branch or commit-based updates. No prerelease installation. A 404 from the latest-release endpoint is treated as no stable release.

## Publisher workflow (repository maintainer)

The repository has no releases at the time 052 was prepared. Commit the approved 050B and 052 changes first. For the first release with this system, for example, change the root `VERSION` to `2.2.11`, commit all intended release changes, and run from the repository root in PowerShell:

```powershell
.\thicc_tool\.venv\Scripts\python.exe .\update_manager.py --build-release .\.updates\packages
```

This reads the committed `HEAD`, not the working tree, and produces `Thicc_Tool-v2.2.11.zip` and `Thicc_Tool-v2.2.11.zip.sha256`. It rejects unrecognized/protected paths and filters the tracked empty runtime lock. The archive is a complete flat-root distribution, not a patch, and must include the approved viewer, GUI, bootstrap, launcher and updater. Inspect both assets before publishing. The checksum is SHA-256 integrity verification, not a cryptographic publisher signature.

Open https://github.com/sshazoxt/Wuwa-Thicc-Tool/releases/new and create tag `v2.2.11` targeting the exact committed HEAD used to build the package. Enter release notes and attach both files. Publish as a normal stable release (not draft or prerelease). The GitHub-generated Source code ZIP is not the install asset. The `VERSION` inside the archive must match the tag; the ZIP name must match exactly. Repeat for each official release. The builder refuses to overwrite an existing package; use a fresh output directory when rebuilding. No release is created by installing this patch.

## Installation safety and scope

- Checks the selected release again, verifies the official asset URL, declared size and SHA-256 (GitHub asset digest or attached checksum), then stages and validates the entire archive. Limits: 512 MiB compressed, 1 GiB expanded, 10,000 archive entries. Rejects unsafe paths, duplicate case-insensitive filenames, symlinks/reparse points, private configuration and buffer paths.
- The launcher holds the existing environment lock during install and checks for running Python instances associated with the tool. Close all other instances, including direct launches. The package installer is not intended to run directly while the GUI is open. The application version is written last. Only files in the allowlisted release package are replaced/added; old files not present in a new package are not removed by 052. A future release requiring deletion of obsolete source files needs an explicit migration or clean-install instructions.
- Replaced application files are backed up under `.updates/backup-*/` and validated. The installer uses per-file atomic replacement and rollback on caught exceptions. It is not an atomic directory swap. On an interrupted transaction the journal blocks normal launcher startup; do not bypass this guard with Launch_direct.bat. The updater never deletes protected originals or generated morphology history. Cache and saved settings remain on disk; the existing source-version manager will invalidate only incompatible computed results as usual. A changed requirements/bootstrap may cause the existing environment setup to run.
- No automatic updater changes to mod directories, `cache/`, `.venv`, environment settings, or `thicc_tool_settings.json`. `.updates/` is excluded from Git.

## Interrupted installation recovery

Close all launcher/GUI/worker processes. Inspect `.updates/backup-*/journal.json`; `installing` means the transaction did not finish. Keep the backup intact. Only after confirming no update is still running, remove an abandoned empty `.updates/install.lock` directory if present. Run the previous or current intact `update_manager.py` with:

```powershell
.\thicc_tool\.venv\Scripts\python.exe .\update_manager.py --recover backup-EXACT_DIRECTORY_NAME
```

Use the actual backup directory name reported by the guard. Recovery restores verified backup files and removes files newly introduced by the interrupted transaction. If backup integrity or permissions prevent rollback, keep all files and recover manually from the backup; do not launch a partially updated installation. Existing completed backups are kept for manual recovery, not automatically cleaned up.

## Validation

16 offline unit tests passed: stable version comparison; no releases/prereleases; missing/mismatched asset; offline error; checksum success/failure; unsafe paths and protected data; case-insensitive duplicates; mismatched package version; missing required files; successful installation preserving cache/settings; injected replacement failure rollback; Git checkout protection; destination symlink protection; interrupted journal recovery; complete install using simulated release bytes; release builder reads committed tree only. GUI and updater Python scripts compile. Tests used synthetic packages and a disposable Git fixture. No real GitHub release was available; native PowerShell 5.1 / WinForms, Windows file locks, Qt and end-to-end release installation have not been tested in this environment. The Front camera correction remains separate and is not included in 052.

Run tests from the project root:

```powershell
.\thicc_tool\.venv\Scripts\python.exe .\tests\test_update_manager_052.py
```
