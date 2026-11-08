import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, InfoIcon} from '@primer/octicons-react'
import {Detail} from '../components/Detail'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import type {CaseEntry} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

function CaseCard({entry}: {entry: CaseEntry}) {
  const navigate = useNavigate()
  const latest = entry.latest
  return (
    <li className="quiet case-card">
      <Stack gap="condensed">
        <p className="mono">
          <span className="tag">{entry.provenance}</span> {entry.repository} · {entry.language}
        </p>
        <h2 className="display display-medium">{entry.title}</h2>
        <p className="note">{entry.purpose}</p>
        <p className="case-question">{entry.question}</p>
        {latest ? (
          <div className="entry-next">
            <p className="mono">
              your latest investigation · {latest.stage_label.toLowerCase()}
              {latest.details.length > 0 ? ` · ${latest.details.join(' · ')}` : ''}
            </p>
            <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
              <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(latest.url)}>
                Resume
              </Button>
              {entry.investigation_count > 1 && (
                <InternalLink to="/history">{entry.investigation_count} investigations in your history</InternalLink>
              )}
            </Stack>
          </div>
        ) : (
          <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(entry.start_url)}>
            Start investigating
          </Button>
        )}
        <p className="note">
          Related practice: historical changes that share “{entry.motif_name}”.
        </p>
      </Stack>
    </li>
  )
}

export function InvestigateScreen() {
  const {data, error, loading} = useApi<{cases: CaseEntry[]}>('/api/investigate')
  useDocumentTitle(titled('Investigate'))
  if (loading) return <Loading label="Opening the authored cases" />
  if (error || !data) return <Failure error={error ?? new Error('Investigations are unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">Investigate</p>
          <h1 className="display display-large">Pending changes with no recorded outcome.</h1>
          <p className="lede">
            Each case is an authored example, written for LiCode and not taken from a real incident. You answer one question
            about the change, run bounded checks against real code in a fresh Python interpreter in your browser, make a
            call, and keep a check that reproduces. A result holds for the path its check exercises and nothing wider.
          </p>
        </Stack>
      </PageLayout.Header>
      <PageLayout.Content>
        <Stack gap="normal">
          <ul className="case-cards">
            {data.cases.map((entry) => (
              <CaseCard key={entry.key} entry={entry} />
            ))}
          </ul>
          <Detail icon={InfoIcon} label="Scope">
            <p className="note">
              Only these authored cases run today. Importing your own repository, running arbitrary code and writing your
              own checks are proposals, not features.
            </p>
          </Detail>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
