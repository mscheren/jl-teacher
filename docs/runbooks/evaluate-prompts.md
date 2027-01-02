# Evaluate Prompts and Models

Shows the effect of a change of a prompt, a model or the reasoning effort. The samples are in
`scripts/evaluation_samples.py` and `scripts/correction_samples.py`.

```bash
uv run python -m scripts.evaluate_prompts         # only shows the number of requests
uv run python -m scripts.evaluate_prompts --yes   # sends them, with the settings from .env
uv run python -m scripts.evaluate_prompts --function correction --model <model> --effort low --yes
uv run python -m scripts.evaluate_prompts --function correction --held-out --repeat 3 --yes
uv run python -m scripts.evaluate_prompts --function focus --language de --level N5 --yes
```

1. Evaluate the present state first, then the change with the same options.
2. Evaluate every level whose template or limits the change affects. `--level` only applies to samples without a level
   of their own.
3. Repeat samples that differ with `--repeat 3`, because answers vary.
4. For corrections, compare the sums of missed, invented and wrongly corrected mistakes. Unanswered texts are not part of
   them. Improve a prompt only with the normal samples and decide with the ones that are held out (`--held-out`).
   `--output <file>` keeps the answers.
5. The learning focus has solutions only from N5 to N3, so evaluate its exercises with `--level`. "Broken" ones have no
   solution or already contain it.
6. Check the language of titles, explanations and of the learning focus in the app: the script cannot distinguish
   languages with Latin letters.

- Every sample takes at least one request from the quota of the API key. The run stops when the quota is exhausted.
- The time per request includes repetitions if the API is overloaded.
- Nothing is stored in the database of the app.
