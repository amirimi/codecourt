import {Dialog, Stack} from '@primer/react'
import {CopyFallback, ShareOptions, useShareCopy} from './ShareOptions'
import {postText, type SharePage} from './shareLink'

/** The share options where a menu can't hold them, such as inside the account menu. */
export function ShareDialog({page, title, onClose}: {page: SharePage; title: string; onClose: () => void}) {
  const {copy, status, fallback} = useShareCopy(page, false)
  return (
    <Dialog title={title} onClose={onClose}>
      <Stack gap="normal">
        <blockquote className="share-post">{postText(page, false)}</blockquote>
        <ShareOptions page={page} label={title} withScore={false} onCopy={(kind) => void copy(kind)} />
        <span className="share-status" role="status">
          {status}
        </span>
        <CopyFallback value={fallback} />
      </Stack>
    </Dialog>
  )
}
