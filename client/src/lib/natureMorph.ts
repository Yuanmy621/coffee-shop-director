import mappingData from "../../../coffee-director-server/skills/coffee-cinematography/nature_morph_mappings.json";
import type cinematography from "../../../coffee-director-server/skills/coffee-cinematography/templates.json";
import type { AssetItem, NatureMorphProfile, ShotRole, StudioBrief } from "@/types/studio";

export const NATURE_PROFILE_LABELS: Record<NatureMorphProfile, string> = {
  matcha_botanical: "茶山竹谷",
  espresso_caramel: "暖金峡谷",
  citrus_sparkling: "晴光海湾",
  berry_floral: "晨雾花谷",
  watermelon_salt_lake: "粉色盐湖",
};

type NatureShot = typeof cinematography.styles.nature_morph.shots[number];
export type NatureMapping = typeof mappingData.matcha_botanical & {
  shot_overrides?: Partial<Record<ShotRole, Partial<NatureShot>>>;
  keyframe_templates?: Record<string, string>;
  veo_shot_templates?: Record<string, string>;
  texture_cues?: { keywords: string[]; text: string }[];
};
const profiles: Record<NatureMorphProfile, NatureMapping> = mappingData;
const priority: NatureMorphProfile[] = ["watermelon_salt_lake", "matcha_botanical", "berry_floral", "citrus_sparkling", "espresso_caramel"];
const colorProfiles = priority.filter((key) => profiles[key].hue_range.length === 2);

function hasKeyword(text: string, keywords: string[]) {
  return keywords.some((word) => /^[a-z]+$/i.test(word)
    ? new RegExp(`(?<![a-z0-9])${word}(?![a-z0-9])`, "i").test(text)
    : text.toLowerCase().includes(word.toLowerCase()));
}

export function storyboardPalette(assets: AssetItem[]) {
  return assets.find(({ visionTags }) => visionTags.dominantColors.length)?.visionTags.dominantColors;
}

function hue(hex: string) {
  const match = hex.trim().match(/^#?([\da-f]{3}|[\da-f]{6})$/i);
  if (!match) return null;
  const digits = match[1].length === 3 ? [...match[1]].map((digit) => digit.repeat(2)).join("") : match[1];
  const [red, green, blue] = [0, 2, 4].map((offset) => Number.parseInt(digits.slice(offset, offset + 2), 16));
  const max = Math.max(red, green, blue);
  const range = max - Math.min(red, green, blue);
  if (!range) return null;
  const sector = max === red ? (green - blue) / range
    : max === green ? 2 + (blue - red) / range : 4 + (red - green) / range;
  return (sector * 60 + 360) % 360;
}

export function resolveNatureMorphProfileId(brief: StudioBrief, palette: string[]): NatureMorphProfile {
  if (brief.natureMorphProfileOverride && profiles[brief.natureMorphProfileOverride]) return brief.natureMorphProfileOverride;
  for (const text of [brief.productName, brief.sellingPoints.join(" ")]) {
    const profile = priority.find((key) => hasKeyword(text, profiles[key].keywords));
    if (profile) return profile;
  }
  const color = hue(palette[0] ?? "");
  if (color === null) return "espresso_caramel";
  const matched = colorProfiles.find((key) => {
    const [start, end] = profiles[key].hue_range;
    return color >= start && color <= end;
  });
  if (matched) return matched;
  const distance = (key: NatureMorphProfile) => Math.min(...profiles[key].hue_range.map((boundary) => {
    const absolute = Math.abs(boundary - color);
    return Math.min(absolute, 360 - absolute);
  }));
  return colorProfiles.reduce((closest, key) => distance(key) < distance(closest) ? key : closest);
}

export function usesSaltLakeRenderer(brief: StudioBrief) {
  return brief.style === "nature_morph" && resolveNatureMorphProfileId(brief, []) === "watermelon_salt_lake";
}

export function resolveNatureMorphProfile(brief: StudioBrief, palette: string[]) {
  const id = resolveNatureMorphProfileId(brief, palette);
  const profile = profiles[id];
  const text = [brief.productName, ...brief.sellingPoints].join(" ");
  const cues = (profile.texture_cues ?? []).filter((cue) => hasKeyword(text, cue.keywords)).map((cue) => cue.text);
  return { ...profile, id, liquid_vortex_texture: [profile.liquid_vortex_texture, ...cues].join(", ") };
}
