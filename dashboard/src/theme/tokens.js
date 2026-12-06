// Design tokens, JS side (CT-3.3.2). The CSS custom properties in tokens.css
// hold the same values (tokens.test.js checks they agree); use this module
// where CSS can't reach, e.g. D3 fills in the flow bar (CT-3.5).
//
// Blame scale: gray "no blame", then one red hue light -> dark. The four red
// steps were checked with the dataviz palette validator as an ordinal ramp
// on the white surface (monotone lightness, visible step gaps, light end
// >= 2:1, single hue). Scores are QUANTISED to these validated steps rather
// than interpolated; the flow bar always prints the percentage too, so the
// color never carries the value alone. The darkest step is deliberately darker
// than the reserved danger/critical status red.

export const BLAME_STEPS = [
  // max = upper bound of the bucket (inclusive); 0 means exactly zero blame
  { max: 0, fill: '#dcdcdc', ink: '#191919', label: 'no blame' },
  { max: 0.25, fill: '#ec9a91', ink: '#191919', label: '≤ 25%' },
  { max: 0.5, fill: '#e06c62', ink: '#191919', label: '≤ 50%' },
  { max: 0.75, fill: '#c9433a', ink: '#ffffff', label: '≤ 75%' },
  { max: 1, fill: '#9b1c22', ink: '#ffffff', label: '≤ 100%' },
]

export function blameStep(score) {
  const s = Number(score)
  if (!Number.isFinite(s) || s <= 0) return 0
  const i = BLAME_STEPS.findIndex((step) => s <= step.max)
  return i === -1 ? BLAME_STEPS.length - 1 : i
}

export const blameColor = (score) => BLAME_STEPS[blameStep(score)].fill
export const blameInk = (score) => BLAME_STEPS[blameStep(score)].ink

// Reserved status colors: always shown with an icon + label, never alone.
export const STATUS = {
  success: { fg: '#006c10', mark: '#0aac23', bg: '#e8f6ea' },
  danger: { fg: '#b42318', mark: '#dc3c3d', bg: '#fdecec' },
  warning: { fg: '#8a5300', mark: '#fbb315', bg: '#fff5dd' },
  info: { fg: '#1b64be', mark: '#2370cd', bg: '#e8f1fc' },
  neutral: { fg: '#4d4d4d', mark: '#8a8a8a', bg: '#efefef' },
}

export const INK = {
  primary: '#191919',
  secondary: '#666666',
  surface: '#ffffff',
  page: '#f9f9f9',
  gridline: '#e7e7e7',
  baseline: '#c2c2c2',
  accent: '#2370cd',
}

// WCAG relative-luminance contrast ratio, for tests and ad-hoc checks.
export function contrast(a, b) {
  const lum = (hex) => {
    const v = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    const [r, g, bl] = v.map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl
  }
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
