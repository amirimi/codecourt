import type {ReactNode} from 'react'
import {InternalLink} from './InternalLink'
import {InlineCode} from './track/InlineCode'
import type {CaseIntroduction} from '../types'

type Level = 'h1' | 'h2' | 'h3'

function count(value: number, one: string, many: string) {
  if (value === 1) return one
  return `${value} ${many}`
}

/** Language, area and the amount of code, so a reader can tell whether a case suits them before opening it. */
export function factsLine(introduction: CaseIntroduction) {
  return [
    introduction.language,
    introduction.area,
    count(introduction.file_count, 'One file', 'files'),
    count(introduction.changed_lines, '1 changed line', 'changed lines'),
  ].join(' · ')
}

function projectLine(introduction: CaseIntroduction) {
  if (introduction.version_context) return `${introduction.project} · ${introduction.version_context}`
  return introduction.project
}

interface Props {
  introduction: CaseIntroduction
  level: Level
  to?: string
  ask?: ReactNode
}

/**
 * How Home, the archive and the review page introduce a case. It leads with the decision the reader makes and a
 * neutral situation, and never says anything about the recorded outcome.
 */
export function CaseIntro({introduction, level, to, ask}: Props) {
  const Heading = level
  let heading = <>{introduction.heading}</>
  if (to) heading = <InternalLink to={to}>{introduction.heading}</InternalLink>
  return (
    <div className="case-intro">
      <p className="case-intro-project">{projectLine(introduction)}</p>
      <Heading className={`case-intro-heading case-intro-heading--${level}`}>{heading}</Heading>
      <p className="case-intro-situation">
        <InlineCode text={introduction.situation} />
      </p>
      {ask}
      <p className="case-intro-facts">{factsLine(introduction)}</p>
      {introduction.background && (
        <p className="case-intro-background">Useful background: {introduction.background}</p>
      )}
      {introduction.question && (
        <p className="case-intro-original">Original title: {introduction.original_title}</p>
      )}
    </div>
  )
}
