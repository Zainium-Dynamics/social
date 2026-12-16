# social

Social assets for Zainium Dynamics.

```
templates/     post templates (SVG) + fonts + logo
screenshots/   OS screenshots to drop into posts
posts/         finished daily graphics (pushed here)
```

## Templates

Grey card, black & white. Logo + "Zainium OS / Zainium Dynamics" lockup, headline,
and a black footer bar (tagline + zainiumdynamics.tech). Two layouts per size — one
with a framed screenshot/terminal area, one text-only.

| file | size | use |
|------|------|-----|
| `post-square.svg` / `post-square-text.svg` | 1080×1080 | Instagram feed |
| `post-portrait.svg` / `post-portrait-text.svg` | 1080×1350 | feed (biggest presence) |
| `post-story.svg` / `post-story-text.svg` | 1080×1920 | stories / reels |

Fonts match the website — Special Elite (display) + Anonymous Pro (mono) — and are
embedded as base64, and the logo is inlined, so each file is self-contained and a PNG
export renders exactly without anything installed. `templates/fonts/` keeps the raw
TTFs; `templates/assets/logo.svg` is the icon (swap to change it everywhere, then
re-run the generator).

Edit the `SLOT` blocks (date, headline, body, screenshot `xlink:href`) for each post.

Export to PNG (match the file's size):

```
rsvg-convert -w 1080 -h 1350 templates/post-portrait.svg -o posts/2026-12-16.png
```
