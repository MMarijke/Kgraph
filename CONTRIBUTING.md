# Contributing

Thanks for helping! The project is deliberately small: a standard-library Python backend and a no-build-step
JavaScript front end.

```bash
git clone <your fork> && cd kgraph
python -m kgraph demo                          # run the app on the bundled example notes
python -m unittest discover -s tests -v        # unit + API tests (no dependencies)
pip install -e ".[dev]" && playwright install chromium
python tests/e2e_check.py                      # drives the real UI in headless Chromium
ruff check .                                   # lint
```

Guidelines

* Keep the runtime dependency-free (standard library only) and keep the front end buildless. D3 is vendored
  in `kgraph/static/vendor/`; if you update it, also update its license file.
* Add a test for every behaviour change. Parser and analysis changes belong in `tests/test_kgraph.py`;
  UI behaviour in `tests/e2e_check.py`.
* The app must stay read-only with respect to the user's notes and must stay bound to localhost by default.
* Run the lint and both test suites before opening a pull request.
