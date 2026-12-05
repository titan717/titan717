# Profile assets

This directory documents the TITAN717 profile asset system.

## Assets

- `../assets/profile/hero.svg` — animated introduction
- `../assets/profile/divider.svg` — reusable section divider
- `../assets/profile/footer.svg` — closing composition
- `../assets/profile/projects/*.svg` — original project cards
- `../assets/profile/fallback/hero-static.svg` — static hero fallback

## Compatibility

The SVGs are self-contained and use CSS animations only. They contain no JavaScript, external fonts, external images, or `foreignObject` elements. A `prefers-reduced-motion` rule disables animation for users who request reduced motion.

Update project artwork only after verifying the project's current README, source code, and public positioning.
