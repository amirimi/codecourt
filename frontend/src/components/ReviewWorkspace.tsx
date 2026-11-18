import type {ReactNode} from 'react'
import {PageLayout} from '@primer/react'
import type {DiffLayout} from '../diffLayout'

interface Props {
  header: ReactNode
  code: ReactNode
  rail?: ReactNode
  railLabel: string
  layout: DiffLayout
  className?: string
}

/**
 * The review workspace: code beside a rail of reasoning, shared by practice cases and investigations. Unified code
 * gets a reading measure and the rest of the row stays as margin. Split code takes the room the rail leaves. Below
 * 1012px the rail follows the code. A page with no rail, such as a journey case, gives the code the whole row.
 */
export function ReviewWorkspace({header, code, rail, railLabel, layout, className = ''}: Props) {
  let body = 'workspace-frame workspace-body'
  if (!rail) body = `${body} workspace-body--single`
  return (
    <PageLayout
      containerWidth="full"
      padding="none"
      rowGap="none"
      columnGap="none"
      className={`register-tool workspace workspace--${layout} ${className}`}
    >
      <PageLayout.Header divider="line" className="workspace-header">
        <div className="workspace-frame">{header}</div>
      </PageLayout.Header>
      <PageLayout.Content width="full">
        <div className={body}>
          <div className="workspace-code">{code}</div>
          {rail && (
            <aside className="workspace-rail" aria-label={railLabel}>
              {rail}
            </aside>
          )}
        </div>
      </PageLayout.Content>
    </PageLayout>
  )
}
