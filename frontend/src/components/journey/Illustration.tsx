import {useEffect, useId, useLayoutEffect, useRef, useState} from 'react'
import {Button, IconButton, SegmentedControl} from '@primer/react'
import {ChevronLeftIcon, ChevronRightIcon} from '@primer/octicons-react'
import {mountDrawing, showStep} from '../../drawing'
import {InlineCode} from './InlineCode'
import {Citation} from './Citation'
import type {IllustrationScene, JourneyCase, UnwindCite} from '../../types'

export const STEP_MS = 2_400

interface Props {
  label: string
  svg: string
  scenes: IllustrationScene[]
  journeyCase: JourneyCase
  onShowCite: (cite: UnwindCite) => void
  onStep?: (cite: UnwindCite) => void
}

function plain(text: string) {
  return text.replaceAll('`', '')
}

function replayLabel(playing: boolean) {
  if (playing) return 'Pause'
  return 'Replay'
}

function SceneChoice({scenes, current, onChoose}: {scenes: IllustrationScene[]; current: string; onChoose: (key: string) => void}) {
  if (scenes.length === 1) return <span className="illustration-scene">{scenes[0].label}</span>
  return (
    <SegmentedControl aria-label="Which code the illustration follows" size="small">
      {scenes.map((scene) => (
        <SegmentedControl.Button key={scene.key} selected={scene.key === current} onClick={() => onChoose(scene.key)}>
          {scene.label}
        </SegmentedControl.Button>
      ))}
    </SegmentedControl>
  )
}

/**
 * A drawing the curator made for one case, stepped through one numbered step at a time. Each step lights the parts it
 * depicts and cites the line it rests on. It moves only when the learner steps or presses Replay, and Replay stops at
 * the last step.
 */
export function Illustration({label, svg, scenes, journeyCase, onShowCite, onStep}: Props) {
  const prefix = `drawing-${useId().replace(/[^A-Za-z0-9]/g, '')}`
  const holder = useRef<HTMLDivElement>(null)
  const drawing = useRef<Element | null>(null)
  const [sceneKey, setSceneKey] = useState(scenes[0].key)
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const scene = scenes.find((candidate) => candidate.key === sceneKey) ?? scenes[0]
  const total = scene.steps.length
  const shown = scene.steps[step]

  useLayoutEffect(() => {
    const mounted = mountDrawing(svg, prefix)
    drawing.current = mounted
    if (mounted) holder.current?.replaceChildren(mounted)
  }, [svg, prefix])

  useLayoutEffect(() => {
    if (drawing.current) showStep(drawing.current, scene, step)
  }, [scene, step, svg])

  useEffect(() => {
    onStep?.(shown.cite)
  }, [shown])

  useEffect(() => {
    if (!playing) return
    const timer = window.setInterval(() => setStep((current) => Math.min(current + 1, total - 1)), STEP_MS)
    return () => window.clearInterval(timer)
  }, [playing, total])

  useEffect(() => {
    if (playing && step === total - 1) setPlaying(false)
  }, [playing, step, total])

  function replay() {
    if (playing) {
      setPlaying(false)
      return
    }
    if (step === total - 1) setStep(0)
    setPlaying(true)
  }

  function go(index: number) {
    setPlaying(false)
    setStep(index)
  }

  function chooseScene(key: string) {
    setPlaying(false)
    setSceneKey(key)
    setStep(0)
  }

  return (
    <figure className="illustration" aria-label={label}>
      <div className="illustration-head">
        <SceneChoice scenes={scenes} current={scene.key} onChoose={chooseScene} />
      </div>
      <figcaption className="illustration-trace" aria-live="polite">
        {scene.steps.map((each, index) => (
          <div
            key={`${scene.key}-${index}`}
            className="illustration-caption"
            data-current={index === step}
            aria-hidden={index === step ? undefined : true}
          >
            <p className="illustration-title">
              <InlineCode text={each.title} />
            </p>
            <p className="illustration-text">
              <InlineCode text={each.text} />
            </p>
            <Citation cite={each.cite} journeyCase={journeyCase} onShow={onShowCite} />
          </div>
        ))}
      </figcaption>
      <div className="illustration-transport">
        <Button size="small" onClick={replay}>
          {replayLabel(playing)}
        </Button>
        <IconButton size="small" icon={ChevronLeftIcon} aria-label="Previous step" disabled={step === 0} onClick={() => go(step - 1)} />
        <ol className="illustration-steps" aria-label={`Step ${step + 1} of ${total}`}>
          {scene.steps.map((_, index) => (
            <li key={`${scene.key}-${index}`}>
              <button
                type="button"
                className="illustration-step"
                aria-label={`Step ${index + 1}`}
                aria-current={index === step ? 'step' : undefined}
                title={`Step ${index + 1}`}
                onClick={() => go(index)}
              />
            </li>
          ))}
        </ol>
        <IconButton size="small" icon={ChevronRightIcon} aria-label="Next step" disabled={step === total - 1} onClick={() => go(step + 1)} />
      </div>
      <div
        ref={holder}
        className="illustration-drawing"
        role="img"
        aria-label={`${label}. Step ${step + 1} of ${total}: ${plain(shown.title)}`}
      />
    </figure>
  )
}
