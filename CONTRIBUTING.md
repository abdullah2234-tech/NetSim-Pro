# Contributing

For a simulation bug, share a minimal configuration, protocol, seed, expected outcome and the first event where the trace differs. Replace personal messages with sample data. For a visual bug, include the operating system, screen scale and a cropped screenshot.

## Check a change

Use Python 3.12 from the repository root. Run without the Python optimization flag so assertions stay enabled.

```sh
python tests.py
python stress.py
python -m unittest -v test_compare
```

The first two commands write reports to `checks/test-results.csv` and `stress.csv`. The command-line tests cover all presets, example import, invalid arguments and the README table.

Install the desktop dependencies for the full suite. On a Linux machine without a display, set `export QT_QPA_PLATFORM=offscreen` first.

```sh
python -m pip install -r requirements.txt
python review_checks.py
python start.py --check
```

The review checks cover transfer outcomes, CSV comparisons, focus order, socket routing and the guided demo. The desktop check writes screenshots and a summary to `check/` using isolated history. Refresh documentation images from `02-buffer.png` and `06-compare.png` when these views change.

The GitHub Actions workflow runs on Linux and Windows. To check formatting locally, install Ruff and run `ruff check .` and `ruff format --check .`.

## Submit a pull request

1. Create a branch for one change. Add a regression case for any change to protocol behavior.
2. Keep the simulation engine independent of Qt. Keep generated files, personal records and local environments out of commits.
3. Explain the problem, the smallest way to reproduce it and the checks you ran. Include updated screenshots for visible UI changes.

## Optional Windows build

Use the python.org 64-bit CPython 3.12 installation, the pinned Qt packages and the .NET Framework 4.8 C# compiler. The build script expects the compiler in the Windows Framework64 folder. Run from a PowerShell session with the correct Python environment active.

```powershell
python build.py --full
Start-Process -FilePath .\build\NetSim-Pro-3.exe -ArgumentList '--check' -Wait
Get-Content .\NetSim-check\success.txt
```

The launcher extracts the runtime to a temporary directory, runs the desktop application and removes its temporary files on exit. Review [third-party notices](NOTICE.txt) before distributing a binary. The source archive contains no prebuilt executable.
