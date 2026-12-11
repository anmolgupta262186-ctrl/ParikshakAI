# ParikshakAI

- Follow the milestone scope in [PLANS.md](PLANS.md) and record measured results, commands, and limitations in [PROGRESS.md](PROGRESS.md).
- Use the uv-managed project environment with Python 3.12. Leave host Python packages unchanged. Run `uv sync --locked` and `uv run --locked pytest` from the repository root.
- Keep runtime dependencies proportional to the active milestone. Future model workloads are CPU-only and start with at most four training threads across the workload.
- Keep raw CSVs, normalized datasets, model artifacts, and secrets out of Git. Attribute upstream sources and verify pinned input bytes.
- Treat a CI cycle as the pre-execution information cutoff. Keep labels and unverified runtime data outside the model feature contract. Use complete chronological cycles for splits and holdout evaluation.
- Use small independent fixtures in tests. Distinguish measurements from proposals. Get explicit direction before starting a later milestone, committing, or pushing.
