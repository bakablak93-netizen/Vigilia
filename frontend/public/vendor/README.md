# Local third-party assets (offline demo)

Served as static files by Vite from `frontend/public/`, so the demo and `pitch.html` work without internet.

| Path | Source | License |
|---|---|---|
| `three/three.module.min.js` | npm `three@0.160.0` (r160), `build/three.module.min.js` | MIT, `three/LICENSE` |
| `fonts/*.woff2`, `fonts/fonts.css` | npm `@fontsource-variable/*@5.3.0`, variable `wght` files, subsets latin, latin-ext (₸), cyrillic, cyrillic-ext (Kazakh letters) | SIL OFL 1.1, `fonts/LICENSE-*.txt` |

To update: `npm pack <package>@<version>`, copy the same files, keep the `unicode-range` values from the
package CSS. The app (`frontend/index.html`) and `pitch.html` share `fonts/fonts.css` (Inter is used by the
app, Manrope and JetBrains Mono by both). Paths in `pitch.html` are relative (`vendor/...`), so it works from any base path.
