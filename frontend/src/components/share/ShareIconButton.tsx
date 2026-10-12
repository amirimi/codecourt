import {useState} from 'react'
import {ActionMenu, Dialog, IconButton, VisuallyHidden} from '@primer/react'
import {CheckIcon, ShareIcon} from '@primer/octicons-react'
import {CopyFallback, ShareOptions, nativeShareAvailable, shareNatively, useShareCopy} from './ShareOptions'
import type {SharePage} from './shareLink'

/**
 * Share a case from a result's corner. The icon opens the same choices as every share menu, or the system share sheet
 * on a phone, and turns into a check while a copy is confirmed.
 */
export function ShareIconButton({page, label}: {page: SharePage; label: string}) {
  const {copy, status, fallback} = useShareCopy(page, false)
  const [dismissed, setDismissed] = useState<string | null>(null)
  let icon = ShareIcon
  if (status) icon = CheckIcon

  return (
    <>
      {nativeShareAvailable() && (
        <IconButton size="small" variant="invisible" icon={icon} aria-label={label} onClick={() => void shareNatively(page, false)} />
      )}
      {!nativeShareAvailable() && (
        <ActionMenu>
          <ActionMenu.Anchor>
            <IconButton size="small" variant="invisible" icon={icon} aria-label={label} data-copied={status !== ''} className="share-icon" />
          </ActionMenu.Anchor>
          <ActionMenu.Overlay>
            <ShareOptions page={page} label={label} withScore={false} onCopy={(kind) => void copy(kind)} />
          </ActionMenu.Overlay>
        </ActionMenu>
      )}
      <VisuallyHidden role="status">{status}</VisuallyHidden>
      {fallback !== null && fallback !== dismissed && (
        <Dialog title={label} width="medium" onClose={() => setDismissed(fallback)}>
          <CopyFallback value={fallback} />
        </Dialog>
      )}
    </>
  )
}
