import {Button} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import type {FollowingJourney} from '../../types'

interface Props {
  following: FollowingJourney | null
  size: 'medium' | 'large'
}

/** The one action after a finished journey: the next journey, or the catalog once every journey is finished. */
export function AfterJourney({following, size}: Props) {
  const navigate = useNavigate()
  let label = 'All journeys'
  let url = '/journeys'
  if (following !== null) {
    label = `Next: ${following.title}`
    url = following.url
  }
  return (
    <Button variant="primary" size={size} labelWrap trailingVisual={ArrowRightIcon} onClick={() => navigate(url)}>
      {label}
    </Button>
  )
}
