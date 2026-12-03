# Local third-party assets (offline demo)

Served as static files by Vite from `frontend/public/`, so the demo and the presentation work without internet.
The main presentation is `pitch_kz.html` (opened by `START_DOCKER.bat`); the old `pitch.html` is kept but no longer linked.

| Path | Source | License |
|---|---|---|
| `three/three.module.min.js` | npm `three@0.160.0` (r160), `build/three.module.min.js` | MIT, `three/LICENSE` |
| `fonts/*.woff2`, `fonts/fonts.css` | npm `@fontsource-variable/*@5.3.0`, variable `wght` files, subsets latin, latin-ext (₸), cyrillic, cyrillic-ext (Kazakh letters) | SIL OFL 1.1, `fonts/LICENSE-*.txt` |

To update: `npm pack <package>@<version>`, copy the same files, keep the `unicode-range` values from the
package CSS. The app (`frontend/index.html`) and `pitch.html` share `fonts/fonts.css` (Inter is used by the
app, Manrope and JetBrains Mono by both). `pitch_kz.html` uses only Onest from `fonts/` through its own
`@font-face` rules (same files and `unicode-range` as `fonts.css`) and draws with plain WebGL, without `three/`.
Paths in both pitch pages are relative (`vendor/...`), so they work from any base path.
