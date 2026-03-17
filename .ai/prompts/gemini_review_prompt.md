# Gemini Review Prompt

Review the current repository changes and current state.

Focus on:

- correctness bugs
- edge cases
- maintainability risks
- alternative approaches
- missing tests

For every finding:

- state severity as `Critical`, `High`, `Medium`, or `Low`
- explain the concrete risk
- point to the file or subsystem involved
- recommend a specific fix

If there are no findings, say so explicitly and name residual risks or testing gaps.
