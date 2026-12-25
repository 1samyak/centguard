# Contributing

Run `python -m unittest discover -s tests -v` from the checkout. New rounding or allocation behavior requires a synthetic known-answer case (include negative values and ties where applicable), plus conservation checks. Keep currency and scale explicit. Never accept float money, silently coerce a bad policy, or rely on dictionary ordering to resolve a tie. Explain a breaking change and expected outputs in the pull request. Avoid new dependencies without discussing the numerical and maintenance cost. Do not include production financial records, secrets or customer details.
