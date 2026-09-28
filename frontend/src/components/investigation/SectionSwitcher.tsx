const sections = [
  {id: 'section-code', label: 'Code'},
  {id: 'section-evidence', label: 'Evidence'},
  {id: 'section-call', label: 'Call'},
]

function jump(id: string) {
  const element = document.getElementById(id)
  if (!element) return
  element.scrollIntoView({block: 'start'})
  const focusable = element.querySelector<HTMLElement>('[role="tab"][aria-selected="true"], h2, button')
  focusable?.focus({preventScroll: true})
}

export function SectionSwitcher() {
  return (
    <nav className="section-switcher" aria-label="Jump within this investigation">
      {sections.map((section) => (
        <button key={section.id} type="button" onClick={() => jump(section.id)}>
          {section.label}
        </button>
      ))}
    </nav>
  )
}
