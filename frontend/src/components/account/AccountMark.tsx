import {useState} from 'react'
import {Avatar} from '@primer/react'
import {PersonIcon} from '@primer/octicons-react'

const SIZE = 20

/**
 * The account button's mark: the Google profile photo when there is one that loads, and the person icon otherwise.
 * The image is decorative because the button already names the account, and it sends no referrer to Google.
 */
export function AccountMark({pictureUrl}: {pictureUrl: string | null}) {
  const [failedFor, setFailedFor] = useState<string | null>(null)
  if (pictureUrl === null || failedFor === pictureUrl) return <PersonIcon size={16} />
  return (
    <Avatar
      src={pictureUrl}
      size={SIZE}
      alt=""
      className="chrome-account-photo"
      referrerPolicy="no-referrer"
      onError={() => setFailedFor(pictureUrl)}
    />
  )
}
