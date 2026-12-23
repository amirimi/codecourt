import type {ReactNode} from 'react'
import {BookIcon, ChevronLeftIcon} from '@primer/octicons-react'
import {Detail} from '../Detail'
import {InternalLink} from '../InternalLink'
import {InlineCode} from '../journey/InlineCode'
import {LanguageName} from '../journey/LanguageName'
import type {Journey, JourneyCase} from '../../types'

interface Props {
  journey: Journey
  journeyCase: JourneyCase
  total: number
  action: ReactNode
}

function plain(text: string) {
  return text.replaceAll('`', '')
}

function projectLine(journeyCase: JourneyCase) {
  const {project, version_context: version} = journeyCase.introduction
  return [project, version].filter(Boolean).join(' · ')
}

/**
 * The case's bar: the journey it belongs to and its place there, the title on one line, and the decision at the right
 * end, where review tools keep it. The situation, the project and its language follow under the bar. On a narrow
 * screen the bar stays at the top while they scroll away.
 */
export function CaseHeader({journey, journeyCase, total, action}: Props) {
  const intro = journeyCase.introduction
  return (
    <>
      <header className="case-header">
        <div className="case-header-main">
          <InternalLink to={journey.url} className="case-header-back">
            <ChevronLeftIcon size={14} aria-hidden="true" />
            {journey.title} · {journeyCase.position} of {total}
          </InternalLink>
          <h1 className="case-header-title" title={plain(intro.heading)}>
            <InlineCode text={intro.heading} />
          </h1>
        </div>
        <div className="case-header-action">{action}</div>
      </header>
      <div className="case-lede">
        <p className="case-lede-situation">
          <InlineCode text={intro.situation} />
          {intro.context && (
            <>
              {' '}
              <InlineCode text={intro.context} />
            </>
          )}
        </p>
        <p className="case-lede-facts">
          {projectLine(journeyCase)} · <LanguageName journey={journey} />
        </p>
        {intro.question && (
          <Detail icon={BookIcon} label="Background">
            <p className="case-intro-original">Original title: {intro.original_title}</p>
          </Detail>
        )}
      </div>
    </>
  )
}
