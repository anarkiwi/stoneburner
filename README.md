# Stoneburner

A proposed protocol for comparing algorithm changes, exploring tradeoffs and confirming improvements with existing project evaluators.

1. Freeze the study and run a baseline and challenger on matching inputs.
2. Map the native comparison to the [example](docs/example.json) and validate it against the [JSON Schema](docs/comparison.schema.json).
3. Apply the [decision and scheduling rules](docs/design.md) and retain the native evidence.

This repository defines the design and interchange format. Execution and release remain with the adopting project.
