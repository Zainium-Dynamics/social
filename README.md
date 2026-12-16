# social

Social assets for Zainium Dynamics.

```
templates/     post templates (1080x1080) + fonts
screenshots/   OS screenshots to drop into posts
posts/         finished daily graphics (pushed here)
```

## Template

`templates/post-template-1080.svg` — 1080x1080, black & white, four bands:

- **0–120** logo + name
- **120–380** headline (Special Elite, ~68px)
- **380–920** screenshot / terminal
- **920–1080** tagline + zainiumdynamics.tech

Fonts match the website — Special Elite (display) and Anonymous Pro (mono) — and
are embedded as base64, so a PNG export renders exactly without the fonts installed.
`templates/fonts/` keeps the raw TTFs; `templates/assets/logo.svg` is a placeholder,
swap it for the logo+name lockup.

Edit the `SLOT` blocks (date, headline, screenshot `xlink:href`) for each day's post.

Export to PNG:

```
rsvg-convert -w 1080 -h 1080 templates/post-template-1080.svg -o posts/2026-12-16.png
```
