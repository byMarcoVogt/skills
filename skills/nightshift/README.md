# nightshift

Builds everything in a GitHub Project's Ready column in one unattended night: Triage per repo, then one `ship-it` session per item in the order of their Dependencies, within a concurrency limit. What cannot go on is parked with its reason, and the night ends with a report. Every session it starts runs with the owner marked absent, so nothing waits for input.

`python nightshift.py plan` shows the night without starting anything. It needs `ship-it`, `triage` and `route` from this repo, the pipeline in `.github/pipeline`, and the Claude Code command line.
