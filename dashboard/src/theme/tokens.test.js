import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { BLAME_STEPS, INK, STATUS, blameColor, blameInk, blameStep, contrast } from './tokens.js'

const css = readFileSync(new URL('./tokens.css', import.meta.url), 'utf8')
const cssVar = (name) => {
  const m = new RegExp(`--${name}:\\s*([^;]+);`).exec(css)
  return m ? m[1].trim().toLowerCase() : null
}

test('blame scores are quantised to the validated steps', () => {
  assert.equal(blameStep(0), 0)
  assert.equal(blameStep(-1), 0)
  assert.equal(blameStep(null), 0)
  assert.equal(blameStep(Number.NaN), 0)
  assert.equal(blameStep(0.01), 1)
  assert.equal(blameStep(0.25), 1)
  assert.equal(blameStep(0.26), 2)
  assert.equal(blameStep(0.5), 2)
  assert.equal(blameStep(0.75), 3)
  assert.equal(blameStep(0.82), 4)
  assert.equal(blameStep(1), 4)
  assert.equal(blameStep(7), 4)
  assert.equal(blameColor(1), '#9b1c22')
  assert.equal(blameColor(0), '#dcdcdc')
})

test('any blame at all is visibly different from none', () => {
  assert.notEqual(blameColor(0.001), blameColor(0))
})

test('blame ramp gets darker step by step', () => {
  const lum = BLAME_STEPS.map((s) => contrast(s.fill, '#000000'))
  for (let i = 1; i < lum.length; i += 1) assert.ok(lum[i] < lum[i - 1], `step ${i}`)
})

test('label ink on every blame step meets 4.5:1 and is the better choice', () => {
  for (const s of BLAME_STEPS) {
    const other = s.ink === '#ffffff' ? INK.primary : '#ffffff'
    assert.ok(contrast(s.fill, s.ink) >= 4.5, `${s.fill} with ${s.ink}`)
    assert.ok(contrast(s.fill, s.ink) >= contrast(s.fill, other), s.fill)
  }
  assert.equal(blameInk(1), '#ffffff')
  assert.equal(blameInk(0.1), '#191919')
})

test('status text meets 4.5:1 on its own background and on the surface', () => {
  for (const [name, s] of Object.entries(STATUS)) {
    assert.ok(contrast(s.fg, s.bg) >= 4.5, `${name} fg on bg`)
    assert.ok(contrast(s.fg, INK.surface) >= 4.5, `${name} fg on surface`)
  }
  assert.ok(contrast(INK.primary, INK.surface) >= 7)
  assert.ok(contrast(INK.secondary, INK.surface) >= 4.5)
  assert.ok(contrast(INK.accent, INK.surface) >= 4.5)
})

test('the darkest blame step is not the danger status red', () => {
  assert.notEqual(BLAME_STEPS.at(-1).fill, STATUS.danger.mark)
  assert.notEqual(BLAME_STEPS.at(-1).fill, STATUS.danger.fg)
})

test('tokens.css and tokens.js agree', () => {
  BLAME_STEPS.forEach((s, i) => assert.equal(cssVar(`ct-blame-${i}`), s.fill))
  assert.equal(cssVar('ct-blame-ink-light'), INK.primary)
  assert.equal(cssVar('ct-blame-ink-dark'), '#ffffff')
  for (const [name, s] of Object.entries(STATUS)) {
    assert.equal(cssVar(`ct-${name}`), s.fg, name)
    assert.equal(cssVar(`ct-${name}-mark`), s.mark, name)
    assert.equal(cssVar(`ct-${name}-bg`), s.bg, name)
  }
  assert.equal(cssVar('ct-ink'), INK.primary)
  assert.equal(cssVar('ct-ink-secondary'), INK.secondary)
  assert.equal(cssVar('ct-surface'), INK.surface)
  assert.equal(cssVar('ct-page'), INK.page)
  assert.equal(cssVar('ct-gridline'), INK.gridline)
  assert.equal(cssVar('ct-baseline'), INK.baseline)
  assert.equal(cssVar('ct-accent'), INK.accent)
})
