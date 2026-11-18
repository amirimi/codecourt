import {citeName, citeText} from './cite'
import {Glyph, citeIcon} from './pictographs'
import type {JourneyCase, UnwindCite} from '../../types'

/** A link to one cited line: its pictograph, then the file or view and the line, with the full name in the tooltip. */
export function Citation({cite, journeyCase, onShow}: {cite: UnwindCite; journeyCase: JourneyCase; onShow: (cite: UnwindCite) => void}) {
  const name = citeName(cite, journeyCase)
  return (
    <button type="button" className="link-button citation-link" aria-label={name} title={name} onClick={() => onShow(cite)}>
      <Glyph icon={citeIcon(cite, journeyCase.views)} />
      {citeText(cite, journeyCase)}
    </button>
  )
}
