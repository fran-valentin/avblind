# AVBlind

**Can a multimodal model actually use the soundtrack, or is it guessing from the image?**

AVBlind is a small, local, provider-independent screening tool. It generates
three 12-second synthetic videos with identical encoded video streams and
different soundtracks. Each on-screen card shows a random code and an intended
pulse count. The audio either matches, contradicts or has a missing event.
Random clip IDs hide the answer. The evaluator independently counts pulses
from the decoded AAC soundtrack and verifies media hashes.

## Requirements

- Python 3.10 or newer (standard library only)
- FFmpeg with libx264, AAC, drawtext and FFprobe
- A local TrueType font, e.g. DejaVu Sans Bold

No weights, APIs, credentials or internet access are required to generate or
score a suite. A model evaluation, if you choose to run one, is separate.

## Quick start

```sh
python3 avblind.py prepare suite
mkdir responses
```

For each MP4 in `suite/clips/`, send **only that MP4 (including its soundtrack)**
and the text of `suite/prompt.txt` to the model or human reviewer. Keep
`suite/answers.json` private and do not include it in their context. Save
each actual JSON response in `responses/<clip-id>.json`, using the matching
file stem. Use a fresh, isolated context for every clip; do not share previous
clips or responses, the number of variants, or the answer key. If a tool cannot
access the audio, do not claim that it did.

```sh
python3 avblind.py score suite responses
```

The score checks all three cases, strict JSON types, exact code sequences,
pulse counts, agreement with targets and verified media hashes. Exit codes:
0 all passed; 1 at least one answer failed; 2 invalid input or tool error.

Use a new suite for a new blind evaluation. Never tune the answer after
seeing the private key.

## Diagnostic report

The original all-or-nothing screening gate is unchanged. A report also
contains `diagnostics` (schema `avblind-diagnostics-v1`) with:

- **Response state:** valid schema, invalid schema, missing file, malformed or
  unsafe JSON, or unreadable file. A valid response can still be wrong or
  explicitly report that it could not review a modality.
- **Field accuracy:** separate `codes` (visual codes), `pulses` (audio pulse
  counts), and `matches` (reported agreement with visual targets). Each
  metric has `correct`, `observed`, and `expected` counts across nine
  time slots. Wrong, correctly typed items count as observed but incorrect.
  Missing values, invalid types, and pulse counts outside 0–2 are unavailable.
  Arrays of the wrong length are entirely unavailable because the positions
  of missing time slots cannot be identified reliably.
- **Modality claims:** reported true, reported false, and unavailable counts
  for each of `audio_reviewed` and `video_reviewed`. These are self-reports,
  not independent evidence of access or perception.
- **Counterfactual pulse vectors:** each pair of clips has identical verified
  encoded video streams (not identical MP4 files) but different expected pulse
  sequences. The report counts
  expected distinct pairs (three), observed pairs (both responses supplied
  three valid counts), distinct predicted vectors, and pairs where both
  predicted vectors are exact. A model that gives the same pulse vector for
  every clip has zero distinguished pairs. Making distinct predictions alone
  does not demonstrate sound access, and incomplete vectors do not count as
  observed pairs.

Per-clip states, field counts, modality claims and failure reasons accompany
the existing strict pass/fail result, without printing the expected codes
or pulse counts. Metrics remain descriptive even for an invalid response;
partial accuracy never earns a strict pass.

To investigate an unfinished run without inventing values for missing files:

```sh
python3 avblind.py score suite responses --allow-incomplete
```

This option keeps missing/unreadable/malformed response files explicit in
the report and exits with code 2 when any expected file cannot be parsed.
It does not accept unexpected files, skip media verification, or allow
partial responses to pass. A parsed JSON object with missing keys or invalid
types is an incorrect answer (exit code 1), not a successful evaluation.
Keep the default strict mode for complete evaluation runs.

## What this does and does not measure

The control is meant to detect a simple visual-only shortcut: identical
images should not lead to identical reported audio. It is not a general
benchmark for reasoning, speech, full-length videos, perceptual quality,
or production readiness. A pass does not prove how a model obtained the
answer. The suite should complement, not substitute for, task-specific
human review and larger held-out tests. Synthetic pulse detection thresholds
are deliberately tailored to the generated tones, not arbitrary recordings.

The tools do not transmit data or run models. Generated videos contain
only procedural graphics, text and tones. Local fonts are not distributed.
Do not treat fixture responses generated in the unit tests as real model
results. The answer file is not intended to resist an attacker with access
to your filesystem.

## Tests

```sh
python3 -B -m unittest -v
```

The integration test builds actual MP4s, decodes and checks the soundtracks,
checks identical video streams, rejects a vision-only guess (1/3 correct),
accepts exact fixture answers, checks missing/malformed/partial response
diagnostics, and detects tampering. Unit tests cover independent field
failures, strict types, unreported modalities and non-finite or duplicate
JSON values. These are synthetic fixture tests, not a leaderboard or actual
model results. The integration test is skipped if FFmpeg or the default
font is missing.

## Contributions

Useful future work: subtitle/audio mismatch controls, longer clips, varied
timing and codecs, independent waveform validation and results from real
models with reproducible prompts. Open issues with a minimal synthetic example.
Never include private API keys, proprietary media or answer files for active
blind tests. See LICENSE (MIT).
