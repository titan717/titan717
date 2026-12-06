# Profile graphics

`build.py` pulls live numbers from the GitHub API and writes the Apple-style SVGs in `assets/apple/`,
each in a light and a dark version that the README swaps with `prefers-color-scheme`.

```bash
python3 scripts/build.py           # fetch fresh data (uses GITHUB_TOKEN, or the gh CLI)
python3 scripts/build.py --cached  # redraw from assets/apple/data.json
```

The `Refresh profile stats` workflow runs it every day at 06:00 IST.

The SVGs use system fonts only (SF Pro on Apple devices), no external images or scripts, and CSS
entrance motion that is visible even where animation does not run and is switched off under
`prefers-reduced-motion`.
