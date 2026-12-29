# Contributing to Swarm

Bug reports, fixes and features are welcome. For anything larger than a small fix, please open an issue
first so we can agree on the approach.

## Reporting a bug

Open an issue with:

- what you ran, what you expected and what happened
- the workload file, with addresses and secrets removed
- your operating system, Python version and `swarm --version`
- the `warnings` section of the JSON report, if the numbers look wrong

Reports leave out secrets they recognise, but check the file before you attach it.

## Setting up

You need Python 3.12 or newer. Fork the repository, clone your fork and follow the setup steps in the
[README](README.md#setup). [docs/workflow.md](docs/workflow.md) explains how the code fits together, and
[docs/architecture.md](docs/architecture.md) explains why.

## Making a change

1. Create a branch.
2. Make one change at a time, with tests. For a bug, first write a test that fails because of it.
3. Update `docs/workflow.md` if behaviour or settings change, and add features to its feature log.
4. Run the checks:

   ```bash
   ruff check .
   ruff format --check .
   mypy
   pytest
   ```

5. Commit with a short message that says what the change does, such as "Add spike traffic pattern".
6. Open a pull request that explains the reason for the change.

The same checks run on Linux and Windows for every pull request.

## Guidelines

- **Accuracy comes first.** Effects caused by Swarm must never look like backend behaviour.
- **Keep the request path light.** Anything that pauses the event loop shows up as latency. If you change
  `engine/`, `metrics/` or `transport/`, run `swarm benchmark` before and after, and put both results in
  the pull request.
- **Nothing unbounded.** Memory and task count must depend on the configuration, not on how long a test runs.
- **Never weaken or delete a test to make it pass.** If a test is wrong, explain why in the pull request.
- **Never print or save secrets**, including in error messages.
- **Avoid new dependencies** unless there is a strong reason.

New traffic patterns and HTTP clients have their own steps under "Extending it" in
[docs/workflow.md](docs/workflow.md#8-extending-it).

## Load testing

Only test systems you own or are authorised to test. Don't run tests from this project against public
servers.

## Licence

Contributions are accepted under the project's [MIT licence](LICENSE).
