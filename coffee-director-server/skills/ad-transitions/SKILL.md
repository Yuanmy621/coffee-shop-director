---
name: coffee-ad-transitions
description: Pair opening and closing camera cues with eye-trace, FFmpeg cuts, and sound bridges for vertical coffee films.
---

# Coffee commercial transitions

A style blueprint selects one preset for each adjacent role pair. Each preset owns an English `exit_cue` for the outgoing shot and an `entry_cue` for the incoming shot, plus the shared eye-trace, visual treatment, and sound bridge. Use the preset's alternate pair when the editor applies it to a different pair of roles. Recompute both sides when ordering, reference images, or overrides change. The first shot opens on the poised frame, and the last shot holds on the hero.

| Style and cut | Preset | Picture | Audio |
| --- | --- | --- | --- |
| Fresh 1 → 2 | `match_on_action` | Hard cut on the shared contact phase | Ice starts 0.35 s before the cut |
| Fresh 2 → 3 | `defocus_bokeh` | Rack between matching bokeh positions and fade for 0.28 s | Café ambience extends 0.40 s past the cut |
| Fresh 3 → 4 | `eye_trace_hard_cut` | Keep the settled cup silhouette centered on a hard cut | Quiet cup on wood starts 0.25 s early |
| Warm 1 → 2 | `first_last_frame` | Hard cut for verified matching generated keyframes, with 0.20 s dissolve for independent clips | Steam starts 0.45 s early |
| Warm 2 → 3 | `passing_wipe` | Continue the foreground pass with a 0.22 s wipe | Existing scene sound |
| Warm 3 → 4 | `settled_hero_cut` | Hard cut as the hand clears the centered cup | Cup on wood lands at the cut |
| Flash 1 → 2 | `whip_pan_right` | Gentle rightward camera motion, 0.09 s of horizontal blur on either side, and a 0.16 s slide | Whoosh starts 0.14 s early |
| Flash 2 → 3 | `speed_ramp` | Ramp through 0.25 s per side up to 1.8× at the boundary | Light ice accent lands at the cut |
| Flash 3 → 4 | `beat_hard_cut` | Hard cut at the nearest usable music downbeat | Cup on wood lands at the cut |

Eye-trace positions are normalized portrait coordinates with a top-left origin. Check the outgoing landmark and incoming point of attention against the preset tolerance. Keep the incoming direction, focal depth, and hero scale consistent. The camera should perform one controlled movement and keep the product readable. FFmpeg supplies the strongest blur in a whip transition.

Normalize footage to 1080 × 1920 at 30 fps. Crossfades overlap frames around the boundary. Trim and pad the graph to keep the total edit length. The configured music bar grid comes from the selected hook, track beat anchor, tempo, and meter. Move a marked cut to the nearest usable bar without changing the total length or stored shot durations. Keep the authored boundary when the soundtrack is unavailable or there is no bar in the available window.

For a verified native first/last pair, use the actual selected revisions' shared frame references. Retain a generated take's prompted end beat within its allotted span. An uploaded take's visual impact or hand-release frame still depends on the supplied footage. A signed J/L offset is relative to the resolved cut, and zero-offset effects land directly on it.
