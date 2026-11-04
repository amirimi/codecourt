import {useState} from 'react'
import {ApiError, requestJson} from '../../api'
import type {AddAnswer, OfferedTopic, ResolvedTopic, TopicLabel} from '../../types'

const REFUSED = 'That topic could not be added.'

/**
 * The topics a person has chosen on the page, in order, and the list they choose from. What the server selected comes
 * first, then new choices as they were made. `chosen` stays null until the person changes anything, and until then the
 * choice follows what the server selects, so topics a background read ranks later can still start selected. `hold`
 * takes what is selected as the choice without changing it. The server folds a typed topic into its canonical tag. A
 * typo comes back with the known tag it most likely meant, and nothing is added until the person takes that or sends
 * the same text again with `asTyped`. A typed topic starts chosen. Once removed, a typed or saved topic stays offered
 * under "Added by you" until the page reloads, unless a group already offers it, so one press brings it back.
 */
export function useTopicChoice(initial: readonly string[], listed: readonly OfferedTopic[]) {
  const [chosen, setChosen] = useState<ReadonlySet<string> | null>(null)
  const [added, setAdded] = useState<OfferedTopic[]>([])
  const selected = chosen ?? new Set(initial)
  const offered = [...listed, ...added.filter((topic) => !listed.some((entry) => entry.key === topic.key))]

  function remember(topic: TopicLabel) {
    setAdded((current) => {
      if (current.some((entry) => entry.key === topic.key)) return current
      return [...current, {key: topic.key, label: topic.label, group: 'added'}]
    })
  }

  function toggle(key: string) {
    const changed = new Set(selected)
    if (changed.delete(key)) {
      const removed = offered.find((topic) => topic.key === key && topic.group === 'added')
      if (removed) remember(removed)
    } else {
      changed.add(key)
    }
    setChosen(changed)
  }

  function hold() {
    setChosen((current) => current ?? new Set(initial))
  }

  function keep(topic: TopicLabel) {
    remember(topic)
    setChosen((current) => new Set([...(current ?? initial), topic.key]))
  }

  async function add(text: string, asTyped: boolean): Promise<AddAnswer> {
    let topic: ResolvedTopic
    try {
      topic = await requestJson<ResolvedTopic>('/api/account/topics/resolve', {method: 'POST', body: JSON.stringify({text})})
    } catch (caught) {
      if (caught instanceof ApiError) return {kind: 'refused', message: caught.message}
      return {kind: 'refused', message: REFUSED}
    }
    if (topic.suggestion !== null && !asTyped) return {kind: 'suggested', suggestion: topic.suggestion}
    const typed = {key: topic.key, label: topic.label}
    keep(typed)
    return {kind: 'added', topic: typed}
  }

  return {selected, chosen, offered, toggle, hold, add}
}
