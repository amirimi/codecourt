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
import {lineAnchor} from '../jump'
import type {CitedLine, Side} from '../types'
import {highlightHunks} from './diffHighlight'

const CONTEXT_RADIUS = 3
const EXPAND_STEP = 10
const VIEW_TYPE_KEY = 'licode.diff-view-type'

type ViewType = 'unified' | 'split'

function storedViewType(): ViewType {
  try {
    return window.localStorage.getItem(VIEW_TYPE_KEY) === 'split' ? 'split' : 'unified'
  } catch {
    return 'unified'
  }
}

function rememberViewType(value: ViewType) {
  try {
    window.localStorage.setItem(VIEW_TYPE_KEY, value)
  } catch {
    // A browser that refuses storage still switches views for this visit.
  }
}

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
  compact?: boolean
}

function pathOf(file: FileData) {
  return (file.newPath || file.oldPath).replace(/^[ab]\//, '')
}

export function citationKey(path: string, side: Side, line: number) {
  return `${path}\u0000${side}\u0000${line}`
}

function lineNumber(change: ChangeData, side: Side) {
  const line = side === 'old' ? computeOldLineNumber(change) : computeNewLineNumber(change)
  return line > 0 ? line : null
}

export function initiallyVisible(changes: ChangeData[]) {
  const visible = new Set<number>()
  changes.forEach((change, index) => {
    if (change.type === 'normal') return
    const start = Math.max(0, index - CONTEXT_RADIUS)
    const end = Math.min(changes.length - 1, index + CONTEXT_RADIUS)
    for (let cursor = start; cursor <= end; cursor += 1) visible.add(cursor)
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
    <Decoration className="licode-hunk-header">
      <span aria-hidden="true" />
      <span>{hunk.content}</span>
    </Decoration>
  )
}

function CollapsedHunk({hunk, hunkIndex}: {hunk: HunkData; hunkIndex: number}) {
  const [visible, setVisible] = useState(() => initiallyVisible(hunk.changes))
  const bands = useMemo(() => changeBands(hunk.changes, visible), [hunk.changes, visible])

  useEffect(() => setVisible(initiallyVisible(hunk.changes)), [hunk])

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
          <Decoration key={key} className="licode-context-expander">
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
  const fontStyle = Number(token.fontStyle ?? 0)
  const style: CSSProperties = {
    color: token.color,
    fontStyle: fontStyle & 1 ? 'italic' : undefined,
    fontWeight: fontStyle & 2 ? 600 : undefined,
    textDecoration: fontStyle & 4 ? 'underline' : undefined,
  }
  return (
    <span key={index} style={style}>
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
  compact,
  viewType,
}: {
  file: FileData
  language: string
  citationEnabled: boolean
  locked: boolean
  selected: Set<string>
  toggleCitation: (line: CitedLine) => void
  compact: boolean
  viewType: ViewType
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
  const additions = file.hunks.flatMap((hunk) => hunk.changes).filter((change) => change.type === 'insert').length
  const deletions = file.hunks.flatMap((hunk) => hunk.changes).filter((change) => change.type === 'delete').length

  return (
    <article className="diff-file" data-path={path}>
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
          {(hunks) =>
            compact
              ? hunks.slice(0, 1).map((hunk, index) => <CollapsedHunk key={hunk.content} hunk={hunk} hunkIndex={index} />)
              : hunks.map((hunk, index) => <CollapsedHunk key={hunk.content} hunk={hunk} hunkIndex={index} />)
          }
        </Diff>
      </div>
    </article>
  )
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
  compact = false,
}: Props) {
  const [viewType, setViewType] = useState<ViewType>(storedViewType)
  const files = useMemo(() => parseDiff(patch, {nearbySequences: 'zip'}), [patch])

  function changeViewType(next: ViewType) {
    setViewType(next)
    rememberViewType(next)
  }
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
      className={`diff-view ${compact ? 'diff-view--compact' : ''}`}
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
            {locked
              ? selectedLines.length > 0 && `${selectedLines.length} ${selectedLines.length === 1 ? 'line' : 'lines'} cited with your judgment.`
              : selectedLines.length > 0
                ? `${selectedLines.length} ${selectedLines.length === 1 ? 'line' : 'lines'} cited as evidence.`
                : 'Click a line number to cite it as evidence.'}
            {!locked && selectedLines.length > 0 && (
              <Button size="small" variant="invisible" onClick={() => onSelectedLinesChange?.([])}>Clear</Button>
            )}
          </div>
        )}
        {!citationEnabled && <Label variant="secondary">{language}</Label>}
        </div>
        {!compact && (
          <SegmentedControl aria-label="Diff layout" size="small">
            <SegmentedControl.Button
              selected={viewType === 'unified'}
              leadingIcon={RowsIcon}
              onClick={() => changeViewType('unified')}
            >
              Unified
            </SegmentedControl.Button>
            <SegmentedControl.Button
              selected={viewType === 'split'}
              leadingIcon={ColumnsIcon}
              onClick={() => changeViewType('split')}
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
          compact={compact}
          viewType={viewType}
        />
      ))}
    </section>
  )
}
