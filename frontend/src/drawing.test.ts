import {describe, expect, it} from 'vitest'
import {mountDrawing, showStep} from './drawing'
import {DRAWING, aScene} from './components/journey/journeyFixtures'

describe('a mounted drawing', () => {
  it('prefixes every id, keeps the curator’s name as its part, and follows the arrow to the prefixed marker', () => {
    const root = mountDrawing(DRAWING, 'one')
    expect(root).not.toBeNull()
    expect(root!.querySelector('#one-r1')?.getAttribute('data-part')).toBe('r1')
    expect(root!.querySelector('#r1')).toBeNull()
    expect(root!.querySelector('[data-part="w-r1"]')?.getAttribute('marker-end')).toBe('url(#one-arrow)')
    expect(root!.getAttribute('aria-hidden')).toBe('true')
  })

  it('lets two copies of one drawing share a page without sharing an id', () => {
    const first = mountDrawing(DRAWING, 'first')!
    const second = mountDrawing(DRAWING, 'second')!
    document.body.append(first, second)
    const ids = [...document.querySelectorAll('[id]')].map((element) => element.id)
    expect(new Set(ids).size).toBe(ids.length)
    first.remove()
    second.remove()
  })

  it('refuses text that is not a drawing', () => {
    expect(mountDrawing('<p>not svg</p>', 'x')).toBeNull()
    expect(mountDrawing('<svg', 'x')).toBeNull()
  })

  it('shows exactly the state a step names and hides what its scene hides', () => {
    const root = mountDrawing(DRAWING, 'step')!
    const scene = {...aScene('certificate', 2), hide: ['ctx-cert']}
    scene.steps[1] = {...scene.steps[1], warn: ['ctx']}
    showStep(root, scene, 0)
    const part = (name: string) => root.querySelector(`[data-part="${name}"]`)!
    expect(part('r1')).toHaveClass('is-lit')
    expect(part('ctx')).not.toHaveClass('is-lit')
    expect(part('ctx-cert')).toHaveClass('is-hidden')
    showStep(root, scene, 1)
    expect(part('ctx')).toHaveClass('is-warn')
    expect(part('w-r1')).toHaveClass('is-lit')
    showStep(root, scene, 0)
    expect(part('ctx')).not.toHaveClass('is-warn')
  })
})
