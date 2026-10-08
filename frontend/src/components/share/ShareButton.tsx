import {useEffect, useState} from 'react'
import {ActionList, ActionMenu, Button, Checkbox, FormControl, Stack, TextInput} from '@primer/react'
import {CopyIcon, LinkIcon, ShareIcon} from '@primer/octicons-react'
import {destinationUrl, postText, sharedUrl, type SharePage} from './shareLink'

const CONFIRM_MS = 2_000

interface Props {
  page: SharePage
  label: string
}

type Copied = 'link' | 'text' | null

function origin() {
  return window.location.origin
}

function nativeShareAvailable() {
  return typeof navigator.share === 'function'
}

function copiedMessage(copied: Copied) {
  if (copied === 'link') return 'Link copied'
  if (copied === 'text') return 'Post copied'
  return ''
}

/**
 * Share a LiCode page. A phone opens the system share sheet. Other browsers get LinkedIn, X and copy options. Nothing
 * leaves LiCode until the learner picks a destination, and no third-party script is loaded.
 */
export function ShareButton({page, label}: Props) {
  const [withScore, setWithScore] = useState(false)
  const [copied, setCopied] = useState<Copied>(null)
  const [fallback, setFallback] = useState<string | null>(null)

  useEffect(() => {
    if (copied === null) return
    const timer = window.setTimeout(() => setCopied(null), CONFIRM_MS)
    return () => window.clearTimeout(timer)
  }, [copied])

  async function copy(kind: 'link' | 'text') {
    const url = sharedUrl(origin(), page, 'copy')
    let value = url
    if (kind === 'text') value = `${postText(page, withScore)} ${url}`
    try {
      await navigator.clipboard.writeText(value)
      setFallback(null)
      setCopied(kind)
    } catch {
      setFallback(value)
    }
  }

  async function shareNatively() {
    try {
      await navigator.share({title: page.title, text: postText(page, withScore), url: sharedUrl(origin(), page, 'native')})
    } catch {
      return
    }
  }

  const button = (
    <Button leadingVisual={ShareIcon} aria-label={label} onClick={() => void shareNatively()}>
      Share
    </Button>
  )

  return (
    <Stack gap="condensed" className="share">
      <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
        {nativeShareAvailable() && button}
        {!nativeShareAvailable() && (
          <ActionMenu>
            <ActionMenu.Button leadingVisual={ShareIcon} aria-label={label}>
              Share
            </ActionMenu.Button>
            <ActionMenu.Overlay>
              <ActionList aria-label={label}>
                <ActionList.LinkItem href={destinationUrl(origin(), page, 'linkedin', withScore)} target="_blank" rel="noopener noreferrer">
                  Post on LinkedIn
                </ActionList.LinkItem>
                <ActionList.LinkItem href={destinationUrl(origin(), page, 'x', withScore)} target="_blank" rel="noopener noreferrer">
                  Post on X
                </ActionList.LinkItem>
                <ActionList.Divider />
                <ActionList.Item onSelect={() => void copy('link')}>
                  <ActionList.LeadingVisual>
                    <LinkIcon />
                  </ActionList.LeadingVisual>
                  Copy link
                </ActionList.Item>
                <ActionList.Item onSelect={() => void copy('text')}>
                  <ActionList.LeadingVisual>
                    <CopyIcon />
                  </ActionList.LeadingVisual>
                  Copy post
                </ActionList.Item>
              </ActionList>
            </ActionMenu.Overlay>
          </ActionMenu>
        )}
        <span className="share-status" role="status">
          {copiedMessage(copied)}
        </span>
      </Stack>
      {page.score !== null && (
        <FormControl>
          <Checkbox checked={withScore} onChange={(event) => setWithScore(event.target.checked)} />
          <FormControl.Label>Include my first-try score</FormControl.Label>
        </FormControl>
      )}
      {fallback !== null && (
        <FormControl>
          <FormControl.Label>Copy this</FormControl.Label>
          <TextInput block readOnly value={fallback} onFocus={(event) => event.target.select()} />
        </FormControl>
      )}
    </Stack>
  )
}
