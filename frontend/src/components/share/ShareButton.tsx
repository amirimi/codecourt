import {ActionMenu, Button, Stack} from '@primer/react'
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
 * Share a CodeCourt page. A phone opens the system share sheet. Other browsers get LinkedIn, X and copy options. Nothing
 * leaves CodeCourt until the learner picks a destination, and no third-party script is loaded.
 */
export function ShareButton({page, label, text, look}: Props) {
  const {copy, status, fallback} = useShareCopy(page)

  return (
    <Stack gap="condensed" className="share">
      <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
        {nativeShareAvailable() && (
          <Button variant={look} leadingVisual={ShareIcon} aria-label={label} onClick={() => void shareNatively(page)}>
            {text}
          </Button>
        )}
        {!nativeShareAvailable() && (
          <ActionMenu>
            <ActionMenu.Button variant={look} leadingVisual={ShareIcon} aria-label={label}>
              {text}
            </ActionMenu.Button>
            <ActionMenu.Overlay>
              <ShareOptions page={page} label={label} onCopy={(kind) => void copy(kind)} />
            </ActionMenu.Overlay>
          </ActionMenu>
        )}
        <span className="share-status" role="status">
          {status}
        </span>
      </Stack>
      <CopyFallback value={fallback} />
    </Stack>
  )
}
