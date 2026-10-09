import {useEffect, useState} from 'react'
import {ActionList, FormControl, TextInput} from '@primer/react'
import {CopyIcon, LinkIcon} from '@primer/octicons-react'
import {trackEvent} from '../../analytics'
import {destinationUrl, postText, sharedUrl, type SharePage} from './shareLink'

const CONFIRM_MS = 2_000

type Copied = 'link' | 'post' | null

function origin() {
  return window.location.origin
}

export function nativeShareAvailable() {
  return typeof navigator.share === 'function'
}

/** Hand the post to the system share sheet. Closing the sheet without sharing is not an error. */
export async function shareNatively(page: SharePage, withScore: boolean) {
  trackEvent({name: 'share', kind: page.kind, destination: 'native'})
  try {
    await navigator.share({title: page.title, text: postText(page, withScore), url: sharedUrl(origin(), page, 'native')})
  } catch {
    return
  }
}

function copiedMessage(copied: Copied) {
  if (copied === 'link') return 'Link copied'
  if (copied === 'post') return 'Post copied'
  return ''
}

/** Copying, its brief confirmation, and the selectable text shown when the browser refuses the clipboard. */
export function useShareCopy(page: SharePage, withScore: boolean) {
  const [copied, setCopied] = useState<Copied>(null)
  const [fallback, setFallback] = useState<string | null>(null)

  useEffect(() => {
    if (copied === null) return
    const timer = window.setTimeout(() => setCopied(null), CONFIRM_MS)
    return () => window.clearTimeout(timer)
  }, [copied])

  async function copy(kind: 'link' | 'post') {
    let destination: 'copy-link' | 'copy-post' = 'copy-link'
    if (kind === 'post') destination = 'copy-post'
    trackEvent({name: 'share', kind: page.kind, destination})
    const url = sharedUrl(origin(), page, 'copy')
    let value = url
    if (kind === 'post') value = `${postText(page, withScore)} ${url}`
    try {
      await navigator.clipboard.writeText(value)
      setFallback(null)
      setCopied(kind)
    } catch {
      setFallback(value)
    }
  }

  return {copy, status: copiedMessage(copied), fallback}
}

/** The four destinations, shared by every share menu and dialog so they always offer the same choices. */
export function ShareOptions({page, label, withScore, onCopy}: {
  page: SharePage
  label: string
  withScore: boolean
  onCopy: (kind: 'link' | 'post') => void
}) {
  return (
    <ActionList aria-label={label}>
      <ActionList.LinkItem
        href={destinationUrl(origin(), page, 'linkedin', withScore)}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => trackEvent({name: 'share', kind: page.kind, destination: 'linkedin'})}
      >
        Post on LinkedIn
      </ActionList.LinkItem>
      <ActionList.LinkItem
        href={destinationUrl(origin(), page, 'x', withScore)}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => trackEvent({name: 'share', kind: page.kind, destination: 'x'})}
      >
        Post on X
      </ActionList.LinkItem>
      <ActionList.Divider />
      <ActionList.Item onSelect={() => onCopy('link')}>
        <ActionList.LeadingVisual>
          <LinkIcon />
        </ActionList.LeadingVisual>
        Copy link
      </ActionList.Item>
      <ActionList.Item onSelect={() => onCopy('post')}>
        <ActionList.LeadingVisual>
          <CopyIcon />
        </ActionList.LeadingVisual>
        Copy post
      </ActionList.Item>
    </ActionList>
  )
}

export function CopyFallback({value}: {value: string | null}) {
  if (value === null) return null
  return (
    <FormControl>
      <FormControl.Label>Copy this</FormControl.Label>
      <TextInput block readOnly value={value} onFocus={(event) => event.target.select()} />
    </FormControl>
  )
}
