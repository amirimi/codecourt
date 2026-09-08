import type {PropsWithChildren} from 'react'
import {PageLayout} from '@primer/react'

type Width = 'medium' | 'large' | 'xlarge'

export function PublicationLayout({children, width = 'medium'}: PropsWithChildren<{width?: Width}>) {
  return (
    <PageLayout
      containerWidth={width}
      padding="none"
      rowGap="normal"
      columnGap="normal"
      className="register-publication"
    >
      {children}
    </PageLayout>
  )
}
