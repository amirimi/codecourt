import {useState} from 'react'
import {useNarrow} from './useNarrow'

/**
 * Unified or split, chosen once and remembered in this browser. The workspace sizes its code column from it, so
 * the choice lives here rather than inside the diff. Split needs two code columns, so narrow screens show unified.
 */

export type DiffLayout = 'unified' | 'split'

export interface DiffLayoutChoice {
  layout: DiffLayout
  splitAvailable: boolean
  choose: (layout: DiffLayout) => void
}

const LAYOUT_KEY = 'codecourt.diff-view-type'

function stored(): DiffLayout {
  try {
    if (window.localStorage.getItem(LAYOUT_KEY) === 'split') return 'split'
    return 'unified'
  } catch {
    return 'unified'
  }
}

function remember(layout: DiffLayout) {
  try {
    window.localStorage.setItem(LAYOUT_KEY, layout)
  } catch {
    return
  }
}

export function useDiffLayout(): DiffLayoutChoice {
  const narrow = useNarrow()
  const [chosen, setChosen] = useState<DiffLayout>(stored)
  let layout = chosen
  if (narrow) layout = 'unified'
  return {
    layout,
    splitAvailable: !narrow,
    choose: (next) => {
      setChosen(next)
      remember(next)
    },
  }
}
