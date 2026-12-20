# hermes-log-lean

Hermes plugin: shrinks noisy test/build output to the failure lines before Hermes truncates it for the model.

Wraps nothing and calls nothing — one `transform_terminal_output` hook, pure string processing.

## Status

Being built via T3. Spec in `BRIEF.md`.
