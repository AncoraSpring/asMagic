# Contributing

Use Python 3.10 or later. From the repository root:

```bash
python -m pip install -e ".[dev]"
python -m pytest
python tools/sync_documentation_examples.py --check
python -m build
python -m twine check dist/*
```

The tests use synthetic frames, local transports, and headless MuJoCo models. Include the Python version, OS, and the smallest reproducer in a bug report. For streaming bugs, include the asMagic app version, stream type, and connection method. Use synthetic input or remove identifying data before attaching recordings or diagnostic reports.

Keep runnable receiver examples synchronized with their GitBook chapters. If you have the GitBook source, import and compare the exact chapter code with `python tools/sync_documentation_examples.py --gitbook PATH_TO_GITBOOK` and `python tools/sync_documentation_examples.py --check --gitbook PATH_TO_GITBOOK`. The check also works against the recorded chapter hashes in a standalone checkout.
