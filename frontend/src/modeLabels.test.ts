import {readFileSync, readdirSync, statSync} from 'node:fs'
import {join, relative} from 'node:path'
import {describe, expect, it} from 'vitest'

const ROOT = join(__dirname)
const LABEL = /(?:>|['"`])\s*(Practice|Investigate|Track)\b/

function sources(directory: string): string[] {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name)
    if (statSync(path).isDirectory()) return sources(path)
    if (!/\.tsx?$/.test(name) || /\.test\.tsx?$/.test(name)) return []
    return [path]
  })
}

describe('no rendered label names a mode', () => {
  it('leaves Practice, Investigate and Track out of every string and JSX text', () => {
    const found = sources(ROOT)
      .flatMap((path) =>
        readFileSync(path, 'utf8')
          .split('\n')
          .filter((line) => LABEL.test(line))
          .map((line) => `${relative(ROOT, path)}: ${line.trim()}`),
      )
    expect(found).toEqual([])
  })
})
