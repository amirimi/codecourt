import type {PropsWithChildren} from 'react'
import {PageLayout} from '@primer/react'
import {SiteFooter} from './SiteFooter'
import {TakeOver} from './TakeOver'

export type PublicationWidth = 'medium' | 'large' | 'xlarge'

type Props = PropsWithChildren<{width?: PublicationWidth}>

/** The publication page alone, for a screen that keeps its own actions at the bottom. */
export function PublicationShell({children, width = 'medium'}: Props) {
  return (
    <>
      <TakeOver />
      <PageLayout
        containerWidth={width}
        padding="none"
        rowGap="normal"
        columnGap="normal"
        className="register-publication"
      >
        {children}
      </PageLayout>
    </>
  )
}

/** A publication page, closed by the site's footer. */
export function PublicationLayout({children, width = 'medium'}: Props) {
  return (
    <div className="publication-page">
      <PublicationShell width={width}>{children}</PublicationShell>
      <SiteFooter width={width} />
    </div>
  )
}
