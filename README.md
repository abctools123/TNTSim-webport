# TNTSim Web — Block Coding Edition

[![Live site](https://img.shields.io/badge/live-GitHub%20Pages-blue)](https://abctools123.github.io/TNTSim-webport/)

**Live site:** https://abctools123.github.io/TNTSim-webport/

A browser TNT payload designer/simulator for cubicmeter's Orbital Strike Cannon v2,
with a Scratch-style block editor and real-time 3D WebGL preview.

An unofficial browser version of **TNTSim**, a payload designer/simulator for
cubicmeter's **Orbital Strike Cannon v2** TNT physics.

Open `index.html` directly in a browser, or host this folder as a static site
(GitHub Pages serves `index.html` at the repo root automatically).

## Credits

- **Original TNTSim / LibTNT simulation:** [bmb0136/TNTSim](https://github.com/bmb0136/TNTSim)
  (the upstream repository has no `LICENSE` file; see below).
- **Block coding editor:** [Google Blockly](https://github.com/google/blockly) v13.5.1,
  Apache License 2.0 — license text in `TNTSim-media/Blockly-LICENSE`.
- **Original HTML/Canvas port of the UI and physics:** shared anonymously in a Discord
  community; the original HTML author is unknown. Don't claim you wrote it — credit it
  as "community HTML version, original author unknown".
- **WebGL renderer, block editor integration, presets, fixes and new features:**
  **abctools123** ([GitHub](https://github.com/abctools123)).
- TNT, Minecraft and Orbital Strike Cannon are the property of their respective owners
  (Mojang Studios / cubicmeter). This is a fan-made tool and is not affiliated with or
  endorsed by them.

## Licensing / permission (important)

`bmb0136/TNTSim` does **not** include a license file. Under default copyright law that
means all rights are reserved: there is no explicit permission to copy, modify or
redistribute that code. For a public repo the safe steps are:

1. Open an issue / contact **bmb0136** on GitHub asking for permission and which license
   they want (e.g. MIT). Add their license text or a written permission note here.
2. Until then, describe this as an **unofficial fan project** and link back to the
   original repo. Consider making the repo private or checking with the original author
   before distributing binaries/mirrors.
3. For the HTML version: keep the "original author unknown" credit honest. If you find
   who wrote it on Discord, add their name/link. Don't add a license that claims you own
   the parts you didn't write.
4. Your own additions can be licensed by you (e.g. MIT), but state clearly that the
   upstream/unknown-author parts are not covered by that license.

See `THIRD_PARTY_NOTICES.md` for details.

## Running / deploying

- Local: open `index.html` in Firefox/Chrome. Keep the `TNTSim-media/` folder next to it
  (Blockly icons/cursors).
- GitHub Pages: create the repo, push `index.html`, `TNTSim-media/`, `README.md` and
  `THIRD_PARTY_NOTICES.md`, then Settings → Pages → Deploy from branch `main` / root.
- Presets and settings are saved in the browser's `localStorage` (per origin), not in
  the repo.
