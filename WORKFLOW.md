# Daily post workflow (for Claude web)

Instructions for turning a topic and an optional screenshot into a finished Zainium
Dynamics post in this repo. Read this and the README before making a post.

## What you're working with

- `templates/` holds nine ready SVG templates. Each size comes in three cuts:
  - `post-<size>.svg` — a framed area for a screenshot or terminal shot.
  - `post-<size>-text.svg` — text only, no image.
  - `post-<size>-detail.svg` — a follow-up slide for a carousel.
- Sizes: `square` (1080×1080, normal feed), `portrait` (1080×1350, taller feed),
  `story` (1080×1920, stories and reels).
- Fonts and the logo are already embedded in every template, so the file is complete on
  its own — don't add or re-link fonts.

## The brand — keep to it

- Black and white only. Grey card, black ink. No second colour, ever. The accents are
  the black category tag, the black highlight behind a key word, bold, and the arrow —
  all already in the template.
- Voice is plain and human. Short, concrete, a little dry. Say what the thing does.
  Avoid marketing words (crucial, seamless, powerful, revolutionary, unlock), avoid
  three-adjective runs, avoid exclamation marks. One idea per post.
- The footer tagline (`Systems software you can trust.`) and the site address
  (`zainiumdynamics.tech`) are fixed. Leave them.

## Steps

1. **Pick the format.** One strong line with a screenshot → a `shot` template. A claim
   or quote with no image → a `-text` template. A multi-slide carousel → a `shot` or
   `-text` cover plus one or more `-detail` slides. Default size is `square`; use
   `portrait` when you want more room in the feed, `story` for stories.

2. **Copy the template** into `posts/` as `posts/<YYYY-MM-DD>-<short-slug>.svg`
   (for a carousel, add `-1`, `-2`, … per slide). Edit the copy, never the template.

3. **Fill the slots.** Each template marks them with `<!-- SLOT: ... -->`:
   - *category* — the small black tag, one or two uppercase words (e.g. `SECURITY`,
     `RELEASE`, `KERNEL`). Keep it short so the chip stays tidy.
   - *date* — top right, written `YYYY.MM.DD`.
   - *headline* — the big display line. Keep it to two or three short lines.
   - *body* — the mono text. You may wrap one key term in
     `<tspan font-weight="700">…</tspan>` for bold; the template already black-highlights
     one key phrase, so re-point that to the word you want to stress.
   - *screenshot* — in a `shot` template, set the framed image's `xlink:href` to the
     screenshot's path under `screenshots/`.

4. **Add the screenshot** (shot posts only). Put the image in `screenshots/` first, then
   reference it. If there's no screenshot yet, use a `-text` template instead of leaving
   an empty frame.

5. **Check it reads right.** Lines don't overflow the card, the headline isn't cut off,
   the category tag fits, nothing overlaps the footer bar.

6. **Commit and push.** One post per commit. Author `alizainx <heyalizain@gmail.com>`.
   Subject line short and plain, e.g. `post: 2026-12-17 fs-verity on the sealed base`.
   No extra trailers.

## Carousel shape

Follow the familiar pattern: the first slide is the hook (headline + optional
screenshot, arrow pointing on), and each `-detail` slide carries one point — a short
title and a few lines with the key term stressed. Keep three to five slides; stop when
the point is made.

## If the layout itself needs to change

Don't hand-edit all nine files. Change `templates/generate.py` — the logo, colours,
spacing, and the default slot text all live there — and regenerate. The script rebuilds
every size and cut from the embedded fonts and the logo.
