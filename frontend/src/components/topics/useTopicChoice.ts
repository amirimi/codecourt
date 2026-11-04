import {useState} from 'react'
import {ApiError, requestJson} from '../../api'
import type {AddAnswer, OfferedTopic, ResolvedTopic, TopicLabel} from '../../types'

const REFUSED = 'That topic could not be added.'

/**
 * The topics a person has chosen on the page, in order, and the ones they typed in. What the server selected comes
 * first, then new choices as they were made. Until the person changes anything, the choice follows what the server
 * selects, so topics a background read ranks later can still start selected. The
 * server folds a typed topic into its canonical tag. A typo comes back with the known tag it most likely meant, and
 * nothing is added until the person takes that or sends the same text again with `asTyped`. A kept topic starts
 * chosen and joins the list under "Added by you" unless a group already offers it.
 */
export function useTopicChoice(initial: readonly string[]) {
  const [chosen, setChosen] = useState<ReadonlySet<string> | null>(null)
  const [added, setAdded] = useState<OfferedTopic[]>([])
  const selected = chosen ?? new Set(initial)

  function toggle(key: string) {
    const changed = new Set(selected)
    if (changed.has(key)) {
      changed.delete(key)
    } else {
      changed.add(key)
    }
    setChosen(changed)
  }

  function keep(topic: TopicLabel) {
    setAdded((current) => {
      if (current.some((entry) => entry.key === topic.key)) return current
      return [...current, {...topic, group: 'added'}]
    })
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

  function withAdded(listed: readonly OfferedTopic[]): OfferedTopic[] {
    return [...listed, ...added.filter((topic) => !listed.some((entry) => entry.key === topic.key))]
  }

  function reset() {
    setChosen(null)
  }

  return {selected, toggle, add, withAdded, reset}
}
