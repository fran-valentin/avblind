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
file stem. If a tool cannot access the audio, do not claim that it did.

```sh
python3 avblind.py score suite responses
```

The score checks all three cases, strict JSON types, exact code sequences,
pulse counts, agreement with targets and verified media hashes. Exit codes:
0 all passed; 1 at least one answer failed; 2 invalid input or tool error.

Use a new suite for a new blind evaluation. Never tune the answer after
seeing the private key.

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
accepts exact fixture answers, and detects tampering. The integration test
is skipped if FFmpeg or the default font is missing.

## Contributions

Useful future work: subtitle/audio mismatch controls, longer clips, varied
timing and codecs, independent waveform validation and results from real
models with reproducible prompts. Open issues with a minimal synthetic example.
Never include private API keys, proprietary media or answer files for active
blind tests. See LICENSE (MIT).
