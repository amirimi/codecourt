import {useState} from 'react'
import {Avatar} from '@primer/react'
import {PersonIcon} from '@primer/octicons-react'

const SIZE = 20

/**
 * The account button's mark: the Google profile photo when there is one that loads, and the person icon otherwise.
 * The image is decorative because the button already names the account, and it sends no referrer to Google.
 */
export function AccountMark({pictureUrl, size = SIZE}: {pictureUrl: string | null; size?: number}) {
  const [failedFor, setFailedFor] = useState<string | null>(null)
  if (pictureUrl === null || failedFor === pictureUrl) return <PersonIcon size={Math.round(size * 0.8)} />
  return (
    <Avatar
      src={pictureUrl}
      size={size}
      alt=""
      className="chrome-account-photo"
      referrerPolicy="no-referrer"
      onError={() => setFailedFor(pictureUrl)}
    />
  )
}
