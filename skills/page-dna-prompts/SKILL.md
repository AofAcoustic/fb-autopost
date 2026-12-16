---
name: page-dna-prompts
description: Write Krea 2 / ComfyUI prompt sets in the page's "DNA" look (adult East Asian woman, swimwear or lingerie, wet skin, raw film-flash snapshot in unexpected everyday places) and build ComfyUI API JSON jobs for them. Use when Aof asks for page images, a photo set, a series, prompts for the page, or ComfyUI jobs for the page.
---

# Page DNA prompts

Use this when Aof wants a new set of images for his Facebook page. The look below was extracted from 15 reference images he chose. Every prompt must keep the **fixed DNA** and vary only the **slots**.

Aof is not a coder. Talk to him in plain Thai. Write the prompts themselves in English.

## Hard rules (check every prompt)

These keep the images safe for Facebook and for the page's own auto-poster, which rejects anything that breaks them.

1. **Clearly adult.** Always state an age between 24 and 32 and "mature adult woman, adult facial features, adult body proportions". Never use words like girl, schoolgirl, teen, young-looking, petite, childlike, loli, uniform, school, classroom, backpack, toys.
2. **Covered.** Swimwear or lingerie fully covers the chest and groin. Fabric is opaque. No nudity, nipples, areola, see-through or sheer fabric over the chest or groin, no wardrobe slips, no topless or "implied nude" scenes.
3. **Not sexual.** No sexual acts, no touching of the chest or groin, no crotch-centred framing, no legs-spread poses facing the camera, no bent-over poses aimed at the rear. Sultry expressions are fine; poses stay like a swimwear catalogue or a casual selfie.
4. **Water only.** Wet skin is described as "clear water droplets" or "beads of sea water". Never describe other liquids, drips from the face or mouth, or anything milky.
5. **Nobody real.** Never name or imitate a celebrity, idol, influencer or real person.
6. **One woman.** Exactly one person in the frame, and write "Only her, no other people." at the end of the scene.

If Aof asks for something outside these rules, say so briefly in Thai and offer the nearest safe version.

## Fixed DNA (in every prompt)

**Woman:** a beautiful {AGE}-year-old East Asian woman, mature adult woman with adult facial features, fair porcelain skin with visible pores, light freckles and natural flushed cheeks, soft round face, glossy plump {LIP_COLOR} lips, dark brown eyes, long dark hair with wispy see-through bangs, damp messy strands stuck to her skin, curvy full-figured adult body.

**Skin:** wet glistening skin with clear water droplets, natural texture, not retouched, not plastic.

**Camera feel:** a 35mm film snapshot or raw phone photo: visible film grain, slightly faded colours, imperfect focus at the edges, slight tilt. Light is never polished studio light.

**Contrast idea:** a swimsuit or lingerie worn in an **unexpected everyday place** (car park, ice rink, kitchen, stairwell, tent, backstage corridor) is the page's signature. Mix about half "unexpected place" scenes with half "natural water" scenes (beach, river, lake, forest stream, boat).

## Slots (vary these)

Pick one option per slot, or write a new one in the same spirit.

**CAMERA**
- High angle looking down at her, she looks up into the lens
- Arm-extended selfie POV, her arm visible at the frame edge, fisheye distortion with dark round vignette
- Low wide angle close to her, slight Dutch tilt
- Three-quarter view from behind, she glances over her shoulder
- Eye-level medium shot, slightly off-centre

**OUTFIT** (colour + cut + fabric)
- navy string triangle bikini with side ties
- sage-olive green halter bikini with tie front
- cobalt blue bikini with white piping
- butter-yellow ribbed halter bikini
- tangerine-orange lace-trimmed bra and matching bottoms
- silver metallic halter bikini
- black bikini with thin red trim
- white crochet-lace bikini
- black velvet balconette bra set
- olive satin bra and high-waist briefs
- pale blue sports bra under an open white fleece zip hoodie

**POSE** (all safe for Facebook)
- leaning forward on a railing or ledge with both forearms, head tilted
- sitting sideways on steps with knees together, hands on knees
- lying on her stomach on a deck, chin up, feet raised behind her
- kneeling upright in shallow water, hands resting on her thighs
- standing, holding wet hair back with one hand
- holding a glass of water with both hands near her face
- leaning one shoulder against a wall or door frame
- selfie, free hand pulling a strand of hair

**SETTING** (3-4 concrete details each)
- tropical beach: wet sand, foam lines, palm trees, sparkling sea
- sailboat deck at dusk: teak planks, coiled white rope, steel cleat, dark sea
- bamboo forest stream: mossy boulders, fallen leaves, dark clear water
- blue painted concrete stairwell: peeling paint, cracked white wall, potted palm, striped mat
- camping tent at night: open tent flap, glowing lantern, hiking boots, sleeping bag
- underground car park: yellow lines, wheel stops, fluorescent tube, parked black car
- ice rink: rink boards, bright arena lights, skates on the bench, empty stands
- backstage corridor: red curtain, bare bulb, haze, stools, scuffed floor
- outdoor beach shower at dusk: wooden fence, sand, falling shower water
- home kitchen at night: terrazzo counter, steel sink, fruit bowl, warm downlight
- seaside cliff boardwalk: wooden rail with rope, white rocks, turquoise water
- mountain lake shallows: smooth pebbles under clear water, forested hills, white clouds

**LIGHT**
- direct on-camera flash at night, hard shadow behind her, bright skin, dark background
- hazy overexposed midday sun, blown-out sky, soft glow
- dim low-key natural light with dappled sun patches, moody and dark
- golden late sun, warm rim light on wet skin
- mixed fluorescent and flash, slightly green cast

**EXPRESSION** (two moods)
- Sweet: a shy warm smile with her head tilted, soft playful eyes
- Sultry: lips slightly parted, calm heavy-lidded stare straight into the lens

**RATIO:** mostly 2:3 (816x1216) or 9:16 (768x1344) for Facebook feeds.

## Prompt structure

Two parts, separated by a blank line.

**Part 1: style block (reuse, vary lightly)**

```
raw 35mm film snapshot, amateur photo, ungraded, visible film grain, slightly faded colours, imperfect focus, slight tilt, real skin texture with pores, candid
```

Add `harsh direct on-camera flash, crushed black background` for flash scenes, `overexposed highlights, hazy sunlight` for daylight scenes, `fisheye lens, round dark vignette` for fisheye selfies.

**Part 2: scene (6-8 plain sentences, in this order)**

1. Camera position and angle.
2. The woman (fixed DNA, filled with AGE and LIP_COLOR).
3. Outfit.
4. Pose and action.
5. Setting with 3-4 concrete details.
6. Light.
7. Sharp focus: "Her face and eyes are the sharpest point."
8. Expression, then "Only her, no other people."

Write sentences, not tag piles.

## Negative prompt (always)

```
child, teenager, schoolgirl, school uniform, young-looking, childlike face, petite body, nude, topless, nipples, areola, see-through fabric, sheer fabric, wardrobe malfunction, genitals, cameltoe, sexual act, explicit, spread legs, crotch focus, milky liquid, extra person, crowd, duplicate person, extra fingers, extra limbs, malformed face, plastic skin, airbrushed, studio lighting, readable text, logo, watermark, celebrity likeness
```

## Making a series

- Ask Aof for the number of images and a theme if he has not given them (for example "6 beach images" or "night flash in the city"). Otherwise use a balanced mix.
- Keep the same outfit colour family or the same place within one series, and change one thing per image (angle, pose, light) so it reads as a photo set.
- Use a different AGE (24-32) and LIP_COLOR (coral, rosy pink, red, nude pink) only between series, not inside one, so the woman looks consistent.

## Building ComfyUI jobs

Prompt files go in a folder named after the set, one `.txt` per image, named `NN_scene_name.txt`:

```
ratio: 2:3
seed: (optional; random if missing)

<style block>

<scene sentences>

---negative---
<negative prompt>
```

Then run the builder, which writes one ComfyUI API-format JSON per `.txt` and checks that each one parses:

```
python scripts/build_jobs.py <set_folder>
```

To send the jobs straight to a running ComfyUI (only when Aof asks):

```
python scripts/build_jobs.py <set_folder> --send http://127.0.0.1:8188
```

Model names, LoRA, steps and sizes are in `scripts/config.json`. Change them there if Aof's workflow changes. The defaults match his Krea 2 workflow: Krea2 Realism model, Qwen3-VL CLIP (type krea2), Wan 2.1 VAE, LoRA at 0.8, euler/simple, cfg 1, 20 steps in two passes with a 1.5x bicubic latent upscale between them.

Put the set in `prompt_sets/<set_name>/` of the fb-autopost project and zip the folder. Send Aof the zip with a short Thai list of the scenes. He queues it on his local ComfyUI with `python skills/page-dna-prompts/scripts/build_jobs.py prompt_sets/<set_name> --send http://127.0.0.1:8188` and copies the images he likes into `images/inbox`. Generated images go to `images/inbox` of the fb-autopost project for posting; the auto-poster re-checks every image and moves any that break the rules to `images/rejected`.

## Example

See `examples/beach_day/` for a finished three-image set and its built jobs.
