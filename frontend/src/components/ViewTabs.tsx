import {useEffect, useRef, type KeyboardEvent, type ReactNode} from 'react'
import type {Icon} from '@primer/octicons-react'
import {typingInto} from '../keys'

export interface ViewTab {
  key: string
  label: string
  content: ReactNode
  opened?: boolean
  icon?: Icon
  marked?: boolean
}

interface Props {
  tabs: ViewTab[]
  active: string
  onChange: (key: string) => void
  label: string
  idPrefix: string
  context?: ReactNode
  shortcuts?: boolean
}

function tabName(tab: ViewTab) {
  if (tab.opened) return `${tab.label}, opened`
  return undefined
}

export function ViewTabs({tabs, active, onChange, label, idPrefix, context, shortcuts = false}: Props) {
  const buttons = useRef<Array<HTMLButtonElement | null>>([])
  const keys = tabs.map((tab) => tab.key)

  useEffect(() => {
    if (!shortcuts) return
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || typingInto(event.target)) return
      if (event.key !== '[' && event.key !== ']') return
      event.preventDefault()
      const step = event.key === ']' ? 1 : -1
      onChange(keys[(keys.indexOf(active) + step + keys.length) % keys.length])
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next = index
    if (event.key === 'ArrowRight') next = (index + 1) % keys.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + keys.length) % keys.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = keys.length - 1
    else return
    event.preventDefault()
    onChange(keys[next])
    buttons.current[next]?.focus()
  }

  return (
    <section className="code-pane" aria-label={label}>
      <div className="code-tabs-row">
        <div className="code-tabs" role="tablist" aria-label={label}>
          {tabs.map((tab, index) => (
            <button
              key={tab.key}
              ref={(element) => {
                buttons.current[index] = element
              }}
              type="button"
              role="tab"
              id={`${idPrefix}-tab-${tab.key}`}
              aria-selected={active === tab.key}
              aria-controls={`${idPrefix}-panel-${tab.key}`}
              tabIndex={active === tab.key ? 0 : -1}
              className={active === tab.key ? 'code-tab on' : 'code-tab'}
              onClick={() => onChange(tab.key)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
              aria-label={tabName(tab)}
            >
              {tab.icon && <tab.icon size={16} aria-hidden="true" />}
              {tab.label}
              {tab.opened && <span className="code-tab-dot" aria-hidden="true" />}
              {tab.marked && <span className="code-tab-mark" title="The current step cites this tab" aria-hidden="true" />}
            </button>
          ))}
        </div>
        <div className="code-tabs-context">
          {context}
        </div>
      </div>
      {tabs.map((tab) => (
        <div
          key={tab.key}
          role="tabpanel"
          id={`${idPrefix}-panel-${tab.key}`}
          aria-labelledby={`${idPrefix}-tab-${tab.key}`}
          hidden={active !== tab.key}
          className="code-panel"
        >
          {tab.content}
        </div>
      ))}
    </section>
  )
}
