import {Button, Label} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import type {ReviewItem} from '../types'

interface WeeklyResponse {
  item: ReviewItem
  item_url: string
}

export function WeeklyScreen() {
  const navigate = useNavigate()
  const {data, error, loading} = useApi<WeeklyResponse>('/api/weekly')
  if (loading) return <Loading label="Opening the weekly review" />
  if (error || !data) return <Failure error={error ?? new Error('The weekly item is unavailable.')} />
  const {item} = data

  return (
    <main className="publication-page weekly-page">
      <p className="publication-kicker">REAL CHANGES. YOUR CALL BEFORE HINDSIGHT.</p>
      <article className="weekly-card">
        <header className="weekly-byline">
          <div className="weekly-mark" aria-hidden="true">L/</div>
          <div>
            <strong>LiCode weekly review</strong>
            <p>{item.repository} · 4 min read</p>
          </div>
          <Label variant="secondary">{item.tier}</Label>
        </header>
        <div className="weekly-copy prose-measure">
          <p className="eyebrow">A CHANGE THAT PASSED REVIEW</p>
          <h1>Would you merge this?</h1>
          <p>{item.purpose}</p>
        </div>
        <DiffView
          patch={item.patch}
          language={item.language}
          repository={item.repository}
          additions={item.additions}
          deletions={item.deletions}
          fileCount={item.file_count}
          compact
        />
        <footer className="weekly-question">
          <p>No setup. Read the diff, make the call, then see what happened.</p>
          <Button trailingVisual={ArrowRightIcon} onClick={() => navigate(data.item_url)}>
            Open the diff
          </Button>
        </footer>
      </article>
    </main>
  )
}
