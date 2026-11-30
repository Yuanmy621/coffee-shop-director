---
name: coffee-veo-diagnosis-qc
description: Translate merchant feedback into one-shot Veo prompt repairs while preserving the storyboard, continuity, and rollback.
---

# Single-shot diagnosis and quality control

Check the submitted clip around the first, middle and final frames, including the transition handles. Compare the cup silhouette, rim, label geometry, liquid layers, ice or steam, camera angle, exposure and screen position against its normalized reference and the surrounding cuts. Ask for the merchant-facing tag that best describes the visible problem. Resolve it against `patches.json` when building the repair.

| Tag | Change |
| --- | --- |
| `cup_distorted` | Lock the camera, lower relative motion and enforce exact reference geometry across frames. |
| `too_static` | Accelerate the selected physical action naturally and use one motivated push-in. |
| `lighting_dull` | Add directional backlight for refraction, condensation, and crisp rim highlights while retaining the product's color and ingredients. |
| `change_angle` | Pick the next available angle from `camera_vocabulary.json`, retaining subject identity and eye-trace continuity. |
| `transition_jarring` | Match the established entry direction, keep the eye-trace point stable and complete the assigned exit cue. |

Regenerate the selected shot's Layer B prompt with the patch's positive physical and optical directions. Use the existing entry and exit cues, eye-trace positions, reference frames, merchant notes and soundscape. Leave neighboring shots and their revisions intact. Rebuild the patch from the base directions on each request to keep a single copy in the prompt.

Angle rotation starts after the selected angle in vocabulary order. Prefer angles unused by other shots and by this shot's revision history, then keep rotating to the next distinct angle as the vocabulary is used.

A diagnosis prepares a candidate prompt. When the replacement is generated or imported, version that specific clip and the recipe that created it. Retain the previous playable version so the merchant can compare or restore its camera, prompt, reference and diagnosis. Keep the project mix and the merchant's effects choices when restoring the take.
