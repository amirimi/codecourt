import {useState} from 'react'
import {ActionMenu, Button, Checkbox, FormControl, Stack} from '@primer/react'
import {ShareIcon} from '@primer/octicons-react'
import {CopyFallback, ShareOptions, nativeShareAvailable, shareNatively, useShareCopy} from './ShareOptions'
import type {SharePage} from './shareLink'

type Look = 'default' | 'invisible'

interface Props {
  page: SharePage
  label: string
  text: string
  look: Look
}

/**
 * Share a LiCode page. A phone opens the system share sheet. Other browsers get LinkedIn, X and copy options. Nothing
 * leaves LiCode until the learner picks a destination, and no third-party script is loaded.
 */
export function ShareButton({page, label, text, look}: Props) {
  const [withScore, setWithScore] = useState(false)
  const {copy, status, fallback} = useShareCopy(page, withScore)

  return (
    <Stack gap="condensed" className="share">
      <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
        {nativeShareAvailable() && (
          <Button variant={look} leadingVisual={ShareIcon} aria-label={label} onClick={() => void shareNatively(page, withScore)}>
            {text}
          </Button>
        )}
        {!nativeShareAvailable() && (
          <ActionMenu>
            <ActionMenu.Button variant={look} leadingVisual={ShareIcon} aria-label={label}>
              {text}
            </ActionMenu.Button>
            <ActionMenu.Overlay>
              <ShareOptions page={page} label={label} withScore={withScore} onCopy={(kind) => void copy(kind)} />
            </ActionMenu.Overlay>
          </ActionMenu>
        )}
        <span className="share-status" role="status">
          {status}
        </span>
      </Stack>
      {page.score !== null && (
        <FormControl>
          <Checkbox checked={withScore} onChange={(event) => setWithScore(event.target.checked)} />
          <FormControl.Label>Include my first-try score</FormControl.Label>
        </FormControl>
      )}
      <CopyFallback value={fallback} />
    </Stack>
  )
}
