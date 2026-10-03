import {useState} from 'react'
import {Button, SegmentedControl, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {CaseIntro} from './CaseIntro'
import {InternalLink} from './InternalLink'
import type {StartHere as Pick} from '../types'

const LANGUAGE_KEY = 'licode.start-language'

function storedLanguage() {
  try {
    return window.localStorage.getItem(LANGUAGE_KEY)
  } catch {
    return null
  }
}

function rememberLanguage(language: string) {
  try {
    window.localStorage.setItem(LANGUAGE_KEY, language)
  } catch {
    return
  }
}

interface Props {
  picks: Pick[]
  itemCount: number
}

/** One editorial first case per language. Without a stored choice the first pick, and its language, is shown. */
export function StartHere({picks, itemCount}: Props) {
  const navigate = useNavigate()
  const [language, setLanguage] = useState(() => storedLanguage())
  const pick = picks.find((candidate) => candidate.language === language) ?? picks[0]
  if (!pick) return null

  function choose(next: string) {
    setLanguage(next)
    rememberLanguage(next)
  }

  return (
    <section className="start-here" aria-labelledby="start-here-heading">
      <Stack gap="normal">
        <Stack direction="horizontal" justify="space-between" align="center" gap="condensed" wrap="wrap">
          <p className="eyebrow" id="start-here-heading">
            Start here · {pick.language}
          </p>
          {picks.length > 1 && (
            <SegmentedControl aria-label="Language" size="small">
              {picks.map((candidate) => (
                <SegmentedControl.Button
                  key={candidate.language}
                  selected={candidate.language === pick.language}
                  onClick={() => choose(candidate.language)}
                >
                  {candidate.language}
                </SegmentedControl.Button>
              ))}
            </SegmentedControl>
          )}
        </Stack>
        <CaseIntro introduction={pick.card.introduction} level="h2" />
        <p className="start-here-reason">
          <b>Why start here.</b> {pick.reason}
        </p>
        <Stack gap="condensed">
          <Button
            variant="primary"
            size="large"
            trailingVisual={ArrowRightIcon}
            onClick={() => navigate(pick.card.url)}
          >
            Review this change
          </Button>
          <p className="start-here-more">
            <InternalLink to="/archive">Browse all {itemCount} changes</InternalLink>
            {' · '}
            <InternalLink to="/investigate">Or run checks on a pending change</InternalLink>
          </p>
        </Stack>
      </Stack>
    </section>
  )
}
