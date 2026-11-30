---
name: coffee-cinematography
description: Declarative shot planning and portrait Veo prompt direction for café product commercials.
---

# Coffee cinematography

Use four shots in role order: hook, detail, scene and CTA. Open on visible product action, move to sensory detail, establish the café environment, then hold on a readable packshot. Each style visits at least three distinct shooting setups. The merchant's photograph anchors the cup geometry, drink ingredients and visible branding across every setup. Treat descriptions of recipe details in the blueprints as direction only when supported by the supplied photograph and merchant brief.

## Shot fields

| Field | Direction |
| --- | --- |
| `role` | Assign one of hook, detail, scene or CTA. |
| `scene_location` | Use a concrete café setup with visually distinct background and shot placement. |
| `duration_sec` | Keep editorial duration separate from any generated clip length. |
| `framing` | Look up an approved composition in the camera vocabulary. |
| `camera_angle` | Use one vocabulary angle and keep the geometry consistent throughout the shot. |
| `camera_movement` | Pick one motivated camera move, including a locked tripod when appropriate. |
| `movement_reason` | Explain the viewer attention or product detail served by the move. |
| `pre_action_pose` | Set a poised still composition immediately before the main action. |
| `visual_hook_cue` | Translate a product claim into a texture, color, reflection, layer or other visible feature supported by the brief. |
| `eye_trace_entry` | Record the visual anchor at the beginning as an `[x, y]` coordinate normalized to the portrait frame, measured from its top-left. |
| `eye_trace_exit` | Record the end anchor in the same coordinate system and align it to the next shot's entry at the cut. |
| `transition_entry_cue` | Inherit the previous cut's opening direction and settle the point of attention during the opening beat. |
| `transition_exit_cue` | Set up the next cut with the outgoing direction, focus state or contact event. |
| `generation_mode` | Use image-to-video by default. Use first/last-frame interpolation when the plan calls for an explicit lead-in into the incoming composition. |
| `first_frame_ref` | Use the normalized 9:16 image for the shot. A creative prompt and a frame file are distinct deliverables. |
| `last_frame_ref` | For interpolation, use the incoming shot's normalized opening composition. Keep the two frame assignments explicit even when only one asset is available. |
| `asmr_cue` | Describe one clean coffee sound tied to the principal action. Keep any room sound subtle and speech-free. |
| `sfx_id` | Optionally layer a matching library effect or override the outgoing transition sound. |
| `beat_aligned_duration_sec` | Suggest a duration that puts the next cut near the selected instrumental track's bar grid. Preserve any deliberate edit timing. |

SFX guidance and compiled prompts accompany the shot fields. Eye-trace cues locate a particular point of attention, such as an ice contact point or the original brand mark.

## Two prompt layers

The portrait keyframe directs composition, cup fidelity, optical lighting and the poised pre-action state. The Veo shot directs motion from the supplied image, the two transition beats, changing reflections and close-miked coffee foley with room for the instrumental bed in post. Reserve the lower fifth only in the CTA composition. Keep original frame references in the media controls and merchant offer copy in the export.

Each shot gets one dominant product or camera action and a subtle physical response such as ice settling, window light moving or condensation sparkling. Preserve rigid cup walls, rim geometry, lid fit, original brand marks, the actual beverage layers and realistic refraction. Use the product claim vocabulary in `templates.json` to ground sensory details in the supplied brief. The flash clink shot explicitly calls for one additional matching cup.

Use the previous cut's entry direction during the opening beat and the next cut's exit direction at the end. For a match on action, carry the same specific contact event across the cut. In first/last-frame mode, flow toward the supplied closing image, which also defines the incoming opening composition. For a whip pan, supply a brief, controlled lateral cue and leave the directional effect to the compositor.

The template structure follows the [Google Veo 3.1 prompting guide](https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-veo-3-1).
