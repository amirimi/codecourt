import type {PropsWithChildren} from 'react'
import {PageLayout} from '@primer/react'

export function PublicationLayout({children, voice = false}: PropsWithChildren<{voice?: boolean}>) {
  return (
    <PageLayout
      containerWidth="xlarge"
      padding="none"
      rowGap="normal"
      columnGap="normal"
      className={`register-publication${voice ? ' register-voice' : ''}`}
    >
      {children}
    </PageLayout>
  )
}
