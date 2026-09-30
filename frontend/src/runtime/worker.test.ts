import {describe, expect, it} from 'vitest'
import {BOOTSTRAP, OutputCapture} from './worker'

const encode = (text: string) => new TextEncoder().encode(text)

describe('capturing output', () => {
  it('keeps the start of stdout, where the observation is, up to the limit', () => {
    const stdout = new OutputCapture(5, 'head')
    expect(stdout.write(encode('abc'))).toBe(3)
    stdout.write(encode('defgh'))
    expect(stdout.text()).toBe('abcde')
  })

  it('keeps the end of stderr, where the differences and tracebacks are, up to the limit', () => {
    const stderr = new OutputCapture(4, 'tail')
    for (const chunk of ['one ', 'two ', 'three ', 'four']) stderr.write(encode(chunk))
    expect(stderr.text()).toBe('four')
  })

  it('decodes characters split across writes', () => {
    const stdout = new OutputCapture(10, 'head')
    const bytes = encode('é')
    stdout.write(bytes.slice(0, 1))
    stdout.write(bytes.slice(1))
    expect(stdout.text()).toBe('é')
  })
})

describe('the Python bootstrap', () => {
  it('restores CPython asyncio.run and runs check.py as __main__', () => {
    expect(BOOTSTRAP).toContain('asyncio.run = run_like_cpython')
    expect(BOOTSTRAP).toContain('asyncio.runners.run(main, debug=debug, loop_factory=loop_factory or idle_web_loop)')
    expect(BOOTSTRAP).toContain('runpy.run_path("check.py", run_name="__main__")')
  })
})
