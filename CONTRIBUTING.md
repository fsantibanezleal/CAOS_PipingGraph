# Contributing

Use Python 3.12 in an isolated test environment. Install all tested extras and run both suites from the source checkout.

```text
python -m pip install -e ".[dev,pdf,exchange,science]"
python -m pytest tests/core tests/science
```

The manifest declares Python 3.12 as its minimum. The current CI and release-check interpreter is Python 3.12. Add interpreter-specific evidence before expanding the documented compatibility baseline.

Include a failing regression case for a behavioral change. Use authored or otherwise permitted drawings in tests and keep synthetic truth separate from extraction inputs. Schema changes require versioned producer and consumer checks. Describe matching results as candidates for engineering review.
