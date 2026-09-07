import type {MouseEvent, ReactNode} from 'react'
import {Link} from '@primer/react'
import {useNavigate} from 'react-router-dom'

interface Props {
  to: string
  children: ReactNode
  className?: string
  muted?: boolean
}

export function InternalLink({to, children, className, muted}: Props) {
  const navigate = useNavigate()

  function onClick(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    navigate(to)
  }

  return (
    <Link className={className} href={to} muted={muted} onClick={onClick}>
      {children}
    </Link>
  )
}
