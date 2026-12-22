import type {ReactNode} from 'react'
import {Link} from '@primer/react'
import {useInternalNavigation} from './internalNavigation'

interface Props {
  to: string
  children: ReactNode
  className?: string
  muted?: boolean
  ariaCurrent?: boolean
  label?: string
}

export function InternalLink({to, children, className, muted, ariaCurrent = false, label}: Props) {
  const onClick = useInternalNavigation(to)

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
