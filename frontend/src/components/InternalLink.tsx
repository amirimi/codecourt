import type {MouseEvent, ReactNode} from 'react'
import {Link} from '@primer/react'
import {useNavigate} from 'react-router-dom'

interface Props {
  to: string
  children: ReactNode
  className?: string
  muted?: boolean
  ariaCurrent?: boolean
  label?: string
}

export function InternalLink({to, children, className, muted, ariaCurrent = false, label}: Props) {
  const navigate = useNavigate()

  function onClick(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    navigate(to)
  }

  return (
    <Link
      className={className}
      href={to}
      muted={muted}
      onClick={onClick}
      aria-current={ariaCurrent ? 'page' : undefined}
      aria-label={label}
    >
      {children}
    </Link>
  )
}
