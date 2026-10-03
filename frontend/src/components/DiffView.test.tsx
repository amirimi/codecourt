import {fireEvent, render, screen} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import {DiffView, citationKey, initiallyVisible} from './DiffView'
import type {ChangeData} from 'react-diff-view'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'

vi.mock('@primer/react', async () => {
  const React = await import('react')
  return {
    Button: ({children, leadingVisual: _leading, trailingVisual: _trailing, variant: _variant, block: _block, alignContent: _align, ...props}: Record<string, unknown>) => React.createElement('button', props, children as React.ReactNode),
    IconButton: ({icon: Icon, variant: _variant, ...props}: {icon: React.ComponentType; variant?: string}) => React.createElement('button', props, React.createElement(Icon)),
    Label: ({children}: {children: React.ReactNode}) => React.createElement('span', null, children),
    SegmentedControl: Object.assign(
      ({children}: {children: React.ReactNode}) => React.createElement('div', null, children),
      {
        Button: ({children, selected: _selected, leadingIcon: _icon, ...props}: Record<string, unknown>) =>
          React.createElement('button', props, children as React.ReactNode),
      },
    ),
  }
})

const patch = `diff --git a/labels.go b/labels.go
index 0000000..1111111 100644
--- a/labels.go
+++ b/labels.go
@@ -10,3 +10,3 @@ func labels(code bool) Labels {
 func labels(code bool) Labels {
-\treturn emptyLabels
+\treturn labels
 }
diff --git a/parser.go b/parser.go
index 0000000..1111111 100644
--- a/parser.go
+++ b/parser.go
@@ -1,2 +1,2 @@
 package parser
-const limit = 10
+const limit = 20
`

const UNIFIED = {layout: 'unified' as const, splitAvailable: true, choose: () => undefined}

describe('DiffView', () => {
  it('uses the library parser for multiple files, hunks, both gutters, and changed rows', () => {
    render(
      <DiffView
        patch={patch}
        language="Go"
        repository="acme/repo"
        additions={2}
        deletions={2}
        fileCount={2}
        diffLayout={UNIFIED}
      />,
    )

    expect(screen.getByText('labels.go')).toBeInTheDocument()
    expect(screen.getByText('parser.go')).toBeInTheDocument()
    expect(screen.getByText('@@ -10,3 +10,3 @@ func labels(code bool) Labels {')).toBeInTheDocument()
    expect(document.querySelectorAll('.diff-code-insert')).toHaveLength(2)
    expect(document.querySelectorAll('.diff-code-delete')).toHaveLength(2)
    expect(document.querySelectorAll('.diff-gutter')).not.toHaveLength(0)
  })

  it('persists a side-specific citation through the controlled line list', () => {
    const onChange = vi.fn()
    render(
      <DiffView
        patch={patch}
        language="Go"
        repository="acme/repo"
        additions={2}
        deletions={2}
        fileCount={2}
        diffLayout={UNIFIED}
        citationEnabled
        selectedLines={[]}
        onSelectedLinesChange={onChange}
      />,
    )

    fireEvent.click(screen.getByRole('button', {name: 'Cite line 11 on the old side of labels.go'}))
    expect(onChange).toHaveBeenCalledWith([{path: 'labels.go', side: 'old', line: 11}])
    expect(citationKey('labels.go', 'old', 11)).not.toBe(citationKey('labels.go', 'new', 11))
  })

  it('never hides a changed line when it collapses distant context', () => {
    const changes = Array.from({length: 15}, (_, index) => ({
      type: index === 7 ? 'insert' : 'normal',
    })) as ChangeData[]
    const visible = initiallyVisible(changes)

    expect(visible.has(7)).toBe(true)
    expect(visible.has(4)).toBe(true)
    expect(visible.has(10)).toBe(true)
    expect(visible.has(0)).toBe(false)
  })

  it('pins the specified GitHub diff palette exactly', () => {
    const diffCss = readFileSync(join(process.cwd(), 'src/styles/diff.css'), 'utf8')
    for (const color of ['#e6ffec', '#ccffd8', '#ffebe9', '#ffd7d5', '#abf2bc', '#ffc1c0', '#f6f8fa', '#656d76', '#ffffff', '#d1d9e0']) {
      expect(diffCss).toContain(color)
    }
    expect(diffCss).not.toContain('#e8f3e4')
    expect(diffCss).not.toContain('#dcebd8')
    expect(diffCss).not.toContain('#f9e9e3')
  })
})
