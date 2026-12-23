import {forwardRef, type ReactNode} from 'react'

/**
 * Plain stand-ins for the Primer components the journey pages use, for tests that render them. Vitest cannot load
 * Primer's stylesheets, so a test mocks `@primer/react` with this module and keeps the roles and names a reader
 * relies on.
 */

interface Props {
  children?: ReactNode
  [key: string]: unknown
}

function own(props: Props, ...dropped: string[]) {
  const kept: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(props)) {
    if (!dropped.includes(key)) kept[key] = value
  }
  return kept
}

const BUTTON_ONLY = ['variant', 'leadingVisual', 'trailingVisual', 'loading', 'block', 'size', 'alignContent', 'icon', 'labelWrap']

export const Button = forwardRef<HTMLButtonElement, Props>(function Button(props, ref) {
  const children: ReactNode = (props as Props).children
  return (
    <button type="button" ref={ref} {...own(props, 'children', ...BUTTON_ONLY)}>
      {children}
    </button>
  )
})

export function IconButton(props: Props) {
  return <button type="button" {...own(props, ...BUTTON_ONLY)} />
}

export function Link(props: Props) {
  return <a {...own(props, 'muted')} />
}

export function TextInput(props: Props) {
  return <input {...own(props, 'block', 'trailingAction')} />
}

export function Textarea(props: Props) {
  return <textarea {...own(props, 'block', 'resize')} />
}

export function Stack(props: Props) {
  return <div className={props.className as string | undefined}>{props.children}</div>
}

function Passthrough({children}: Props) {
  return <>{children}</>
}

export const ActionMenu = Object.assign(Passthrough, {
  Button: (props: Props) => <button type="button">{props.children}</button>,
  Anchor: Passthrough,
  Overlay: Passthrough,
})

export const ActionList = Object.assign(Passthrough, {
  LinkItem: (props: Props) => <a href={props.href as string}>{props.children}</a>,
  Item: (props: Props) => <button type="button">{props.children}</button>,
  Divider: () => <hr />,
  LeadingVisual: Passthrough,
})

export function Dialog(props: Props) {
  return (
    <div role="dialog" aria-label={props.title as string}>
      {props.children}
    </div>
  )
}

export const FormControl = Object.assign(Passthrough, {Label: (props: Props) => <label>{props.children}</label>})

export const RadioGroup = Object.assign(Passthrough, {Label: (props: Props) => <span>{props.children}</span>})

export function Radio(props: Props) {
  return <input type="radio" {...own(props)} readOnly />
}

export const SegmentedControl = Object.assign(
  (props: Props) => (
    <div role="group" aria-label={props['aria-label'] as string}>
      {props.children}
    </div>
  ),
  {
    Button: (props: Props) => (
      <button type="button" aria-pressed={Boolean(props.selected)} onClick={props.onClick as () => void}>
        {props.children}
      </button>
    ),
  },
)

export function VisuallyHidden(props: Props) {
  return <span {...own(props)} />
}

export function Checkbox(props: Props) {
  return <input type="checkbox" {...own(props)} />
}

interface OverlayProps {
  open: boolean
  onOpen: () => void
  onClose: () => void
  renderAnchor: (props: {onClick: () => void; 'aria-haspopup': boolean; 'aria-expanded': boolean}) => ReactNode
  overlayProps?: Record<string, unknown>
  children?: ReactNode
}

/** The popover in place, open or closed as its owner says, closing on Escape as Primer's does. */
export function AnchoredOverlay({open, onOpen, onClose, renderAnchor, overlayProps = {}, children}: OverlayProps) {
  return (
    <>
      {renderAnchor({onClick: onOpen, 'aria-haspopup': true, 'aria-expanded': open})}
      {open && (
        <div
          {...overlayProps}
          onKeyDown={(event) => {
            if (event.key === 'Escape') onClose()
          }}
        >
          {children}
        </div>
      )}
    </>
  )
}
