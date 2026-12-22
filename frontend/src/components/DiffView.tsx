import {Fragment, useEffect, useMemo, useState, type CSSProperties, type ReactNode} from 'react'
import {
  Decoration,
  Diff,
  Hunk,
  computeNewLineNumber,
  computeOldLineNumber,
  getChangeKey,
  parseDiff,
  type ChangeData,
  type FileData,
  type HunkData,
  type HunkTokens,
  type RenderGutter,
  type RenderToken,
  type TokenNode,
} from 'react-diff-view'
import {Button, IconButton, Label, SegmentedControl} from '@primer/react'
import {
  ChevronDownIcon,
  ChevronUpIcon,
  CodeIcon,
  ColumnsIcon,
  FileDiffIcon,
  RowsIcon,
} from '@primer/octicons-react'
import {fileAnchor, lineAnchor} from '../jump'
import type {DiffLayout, DiffLayoutChoice} from '../diffLayout'
import type {CitedLine, Side} from '../types'
import {highlightHunks} from './diffHighlight'

const CONTEXT_RADIUS = 3
const EXPAND_STEP = 10
interface Props {
  patch: string
  language: string
  repository: string
  additions: number
  deletions: number
  fileCount: number
  citationEnabled?: boolean
  locked?: boolean
  selectedLines?: CitedLine[]
  onSelectedLinesChange?: (lines: CitedLine[]) => void
  diffLayout: DiffLayoutChoice
}

function pathOf(file: FileData) {
  return (file.newPath || file.oldPath).replace(/^[ab]\//, '')
}

export interface FileTally {
  path: string
  additions: number
  deletions: number
}

function tally(file: FileData): FileTally {
  const changes = file.hunks.flatMap((hunk) => hunk.changes)
  return {
    path: pathOf(file),
    additions: changes.filter((change) => change.type === 'insert').length,
    deletions: changes.filter((change) => change.type === 'delete').length,
  }
}

/** Each file a patch changes, with its additions and deletions, in the patch's order. */
export function fileTallies(patch: string): FileTally[] {
  return parseDiff(patch, {nearbySequences: 'zip'}).map(tally)
}

export function citationKey(path: string, side: Side, line: number) {
  return `${path}\u0000${side}\u0000${line}`
}

function lineNumber(change: ChangeData, side: Side) {
  const line = side === 'old' ? computeOldLineNumber(change) : computeNewLineNumber(change)
  return line > 0 ? line : null
}

function indentOf(text: string) {
  return text.length - text.trimStart().length
}

function bracketBalance(text: string) {
  let balance = 0
  for (const character of text) {
    if ('([{'.includes(character)) balance += 1
    if (')]}'.includes(character)) balance -= 1
  }
  return balance
}

function signatureStart(changes: ChangeData[], end: number) {
  let start = end
  let balance = bracketBalance(changes[end].content)
  while (balance < 0 && start > 0) {
    start -= 1
    balance += bracketBalance(changes[start].content)
  }
  return start
}

export function enclosingHeaders(changes: ChangeData[], index: number) {
  const kept: number[] = []
  if (!changes[index].content.trim()) return kept
  let level = indentOf(changes[index].content)
  for (let cursor = index - 1; cursor >= 0 && level > 0; cursor -= 1) {
    const text = changes[cursor].content
    if (!text.trim() || indentOf(text) >= level) continue
    const start = signatureStart(changes, cursor)
    for (let line = start; line <= cursor; line += 1) kept.push(line)
    level = indentOf(changes[start].content)
    cursor = start
  }
  return kept
}

export function initiallyVisible(changes: ChangeData[]) {
  const visible = new Set<number>()
  changes.forEach((change, index) => {
    if (change.type === 'normal') return
    const start = Math.max(0, index - CONTEXT_RADIUS)
    const end = Math.min(changes.length - 1, index + CONTEXT_RADIUS)
    for (let cursor = start; cursor <= end; cursor += 1) visible.add(cursor)
    for (const header of enclosingHeaders(changes, index)) visible.add(header)
  })
  return visible.size ? visible : new Set(changes.map((_, index) => index))
}

interface ChangeBand {
  hidden: boolean
  start: number
  end: number
}

function changeBands(changes: ChangeData[], visible: Set<number>): ChangeBand[] {
  const output: ChangeBand[] = []
  changes.forEach((_, index) => {
    const hidden = !visible.has(index)
    const last = output.at(-1)
    if (last?.hidden === hidden) last.end = index + 1
    else output.push({hidden, start: index, end: index + 1})
  })
  return output
}

function segment(hunk: HunkData, start: number, end: number): HunkData {
  return {...hunk, changes: hunk.changes.slice(start, end)}
}

function HunkHeader({hunk}: {hunk: HunkData}) {
  return (
    <Decoration className="codecourt-hunk-header">
      <span aria-hidden="true" />
      <span>{hunk.content}</span>
    </Decoration>
  )
}

/** The positions of the changes a citation selects, which stay unfolded wherever they sit. */
function citedPositions(changes: ChangeData[], selectedKeys: string[]) {
  return changes.map((change, index) => ({index, key: getChangeKey(change)})).filter(({key}) => selectedKeys.includes(key)).map(({index}) => index)
}

function CollapsedHunk({hunk, hunkIndex, selectedKeys}: {hunk: HunkData; hunkIndex: number; selectedKeys: string[]}) {
  const [visible, setVisible] = useState(() => initiallyVisible(hunk.changes))
  const bands = useMemo(() => changeBands(hunk.changes, visible), [hunk.changes, visible])

  useEffect(() => setVisible(initiallyVisible(hunk.changes)), [hunk])

  useEffect(() => {
    const cited = citedPositions(hunk.changes, selectedKeys)
    setVisible((current) => {
      if (cited.every((index) => current.has(index))) return current
      return new Set([...current, ...cited])
    })
  }, [hunk, selectedKeys])

  function reveal(start: number, end: number, direction: 'up' | 'down' | 'all') {
    const revealStart = direction === 'up' ? Math.max(start, end - EXPAND_STEP) : start
    const revealEnd = direction === 'down' ? Math.min(end, start + EXPAND_STEP) : end
    setVisible((current) => {
      const next = new Set(current)
      for (let index = revealStart; index < revealEnd; index += 1) next.add(index)
      return next
    })
  }

  return (
    <Fragment>
      <HunkHeader hunk={hunk} />
      {bands.map((band) => {
        const key = `${hunkIndex}-${band.start}-${band.end}`
        if (!band.hidden) return <Hunk key={key} hunk={segment(hunk, band.start, band.end)} />
        const count = band.end - band.start
        return (
          <Decoration key={key} className="codecourt-context-expander">
            <span className="context-expander-icons">
              <IconButton
                size="small"
                variant="invisible"
                icon={ChevronUpIcon}
                aria-label={`Expand ${Math.min(count, EXPAND_STEP)} lines upward`}
                onClick={() => reveal(band.start, band.end, 'up')}
              />
              <IconButton
                size="small"
                variant="invisible"
                icon={ChevronDownIcon}
                aria-label={`Expand ${Math.min(count, EXPAND_STEP)} lines downward`}
                onClick={() => reveal(band.start, band.end, 'down')}
              />
            </span>
            <Button size="small" variant="invisible" onClick={() => reveal(band.start, band.end, 'all')}>
              {count} unchanged {count === 1 ? 'line' : 'lines'}
            </Button>
          </Decoration>
        )
      })}
    </Fragment>
  )
}

function renderShikiToken(token: TokenNode, defaultRender: (token: TokenNode, index: number) => ReactNode, index: number) {
  if (token.type !== 'shiki') return defaultRender(token, index)
  const style: CSSProperties = token.style
  return (
    <span key={index} className="code-token" style={style}>
      {token.children?.map((child, childIndex) => defaultRender(child, childIndex))}
    </span>
  )
}

function FileDiff({
  file,
  language,
  citationEnabled,
  locked,
  selected,
  toggleCitation,
  viewType,
}: {
  file: FileData
  language: string
  citationEnabled: boolean
  locked: boolean
  selected: Set<string>
  toggleCitation: (line: CitedLine) => void
  viewType: DiffLayout
}) {
  const path = pathOf(file)
  const [tokens, setTokens] = useState<HunkTokens | null>(null)

  useEffect(() => {
    let current = true
    setTokens(null)
    highlightHunks(file.hunks, language)
      .then((next) => {
        if (current) setTokens(next)
      })
      .catch(() => {
        if (current) setTokens(null)
      })
    return () => {
      current = false
    }
  }, [file.hunks, language])

  const selectedChanges = useMemo(
    () =>
      file.hunks.flatMap((hunk) => hunk.changes).flatMap((change) => {
        const oldLine = lineNumber(change, 'old')
        const newLine = lineNumber(change, 'new')
        const isSelected =
          (oldLine !== null && selected.has(citationKey(path, 'old', oldLine))) ||
          (newLine !== null && selected.has(citationKey(path, 'new', newLine)))
        return isSelected ? [getChangeKey(change)] : []
      }),
    [file.hunks, path, selected],
  )

  const renderGutter: RenderGutter = ({change, side}) => {
    const number = lineNumber(change, side)
    if (number === null) return null
    const pressed = selected.has(citationKey(path, side, number))
    const anchor = lineAnchor(path, side, number)
    if (!citationEnabled || locked) {
      return (
        <span id={anchor} className={pressed ? 'line-number-static is-cited' : 'line-number-static'}>
          {number}
        </span>
      )
    }
    return (
      <button
        id={anchor}
        type="button"
        className="line-number-button"
        aria-label={`Cite line ${number} on the ${side} side of ${path}`}
        aria-pressed={pressed}
        onClick={() => toggleCitation({path, side, line: number})}
      >
        {number}
      </button>
    )
  }

  const renderToken: RenderToken = (token, defaultRender, index) =>
    renderShikiToken(token, defaultRender, index)
  const {additions, deletions} = tally(file)

  return (
    <article className="diff-file" id={fileAnchor(path)} data-path={path} tabIndex={-1}>
      <header className="diff-file-header">
        <span className="diff-file-path"><FileDiffIcon size={16} /> {path}</span>
        <span className="diff-file-tally"><b>+{additions}</b> <b>−{deletions}</b></span>
      </header>
      <div className="diff-scroll" tabIndex={0} aria-label={`Diff for ${path}`}>
        <Diff
          viewType={viewType}
          diffType={file.type}
          hunks={file.hunks}
          tokens={tokens}
          renderToken={renderToken}
          renderGutter={renderGutter}
          selectedChanges={selectedChanges}
        >
          {(hunks) => hunks.map((hunk, index) => <CollapsedHunk key={hunk.content} hunk={hunk} hunkIndex={index} selectedKeys={selectedChanges} />)}
        </Diff>
      </div>
    </article>
  )
}

function citedCount(count: number, locked: boolean) {
  if (count === 0) return ''
  let lines = `${count} lines`
  if (count === 1) lines = '1 line'
  if (locked) return `${lines} cited with your judgment.`
  return `${lines} cited as evidence.`
}

export function DiffView({
  patch,
  language,
  repository,
  additions,
  deletions,
  fileCount,
  citationEnabled = false,
  locked = false,
  selectedLines = [],
  onSelectedLinesChange,
  diffLayout,
}: Props) {
  const viewType = diffLayout.layout
  const files = useMemo(() => parseDiff(patch, {nearbySequences: 'zip'}), [patch])

  const selected = useMemo(
    () => new Set(selectedLines.map((line) => citationKey(line.path, line.side, line.line))),
    [selectedLines],
  )

  function toggleCitation(line: CitedLine) {
    const key = citationKey(line.path, line.side, line.line)
    const next = selected.has(key)
      ? selectedLines.filter((candidate) => citationKey(candidate.path, candidate.side, candidate.line) !== key)
      : [...selectedLines, line]
    onSelectedLinesChange?.(next)
  }

  return (
    <section
      className="diff-view"
      data-view-type={viewType}
      aria-label={`Proposed change to ${repository}`}
    >
      <div className="diff-toolbar">
        <div className="diff-toolbar-group">
        <p>
          <CodeIcon size={16} /> {fileCount} {fileCount === 1 ? 'file' : 'files'} changed
          <span className="diff-total"><b>+{additions}</b> <b>−{deletions}</b></span>
        </p>
        {citationEnabled && (
          <div className="citation-help" role="status">
            {citedCount(selectedLines.length, locked)}
            {!locked && selectedLines.length > 0 && (
              <Button size="small" variant="invisible" onClick={() => onSelectedLinesChange?.([])}>Clear</Button>
            )}
          </div>
        )}
        {!citationEnabled && <Label variant="secondary">{language}</Label>}
        </div>
        {diffLayout.splitAvailable && (
          <SegmentedControl aria-label="Diff layout" size="small">
            <SegmentedControl.Button
              selected={viewType === 'unified'}
              leadingIcon={RowsIcon}
              onClick={() => diffLayout.choose('unified')}
            >
              Unified
            </SegmentedControl.Button>
            <SegmentedControl.Button
              selected={viewType === 'split'}
              leadingIcon={ColumnsIcon}
              onClick={() => diffLayout.choose('split')}
            >
              Split
            </SegmentedControl.Button>
          </SegmentedControl>
        )}
      </div>
      {files.map((file) => (
        <FileDiff
          key={`${file.oldPath}-${file.newPath}`}
          file={file}
          language={language}
          citationEnabled={citationEnabled}
          locked={locked}
          selected={selected}
          toggleCitation={toggleCitation}
          viewType={viewType}
        />
      ))}
    </section>
  )
}
