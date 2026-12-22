import {useLayoutEffect} from 'react'
import {takeOver} from '../publicDocument'

/** Rendered by every screen that is ready to be read, ahead of its own content. */
export function TakeOver() {
  useLayoutEffect(takeOver, [])
  return null
}
