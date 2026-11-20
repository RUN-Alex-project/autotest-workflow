# Mindmap RED Result

Command:

```powershell
python -m pytest tests/mindmap -q --tb=short
```

- Collected: 23
- Failed: 23
- Skipped: 0
- Xfailed: 0
- Collection or fixture errors: 0

Failure reasons:

- `read_mindmap.py` missing: 10 tests
- `render_mindmap.py` missing: 13 tests
- Browser tests explicitly report the missing production renderer;
  Playwright is installed and Chromium is available.

No semantic or browser behavior passed in this stage. All positive assertions
remain pending until the production renderer, reader, comparator, and HTML
projection are implemented.
