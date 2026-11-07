import {useState} from 'react'
import {Dialog, FormControl, IconButton, Radio, RadioGroup, Textarea} from '@primer/react'
import {FlagIcon} from '@primer/octicons-react'
import {requestJson} from '../api'
import type {CaseReport, ReportReason, ReportTarget} from '../types'

const NOTE_LIMIT = 600

const reasons: Array<{value: ReportReason; label: string}> = [
  {value: 'record_wrong', label: 'The record is wrong'},
  {value: 'several_answers', label: 'More than one answer holds'},
  {value: 'too_much_context', label: 'It needs too much context to decide'},
  {value: 'other', label: 'Something else'},
]

/** A track case offers ungraded directions, so its report cannot say more than one answer holds. */
function reasonsFor(target: ReportTarget) {
  if ('attempt_id' in target) return reasons.filter((reason) => reason.value !== 'several_answers')
  return reasons
}

function ready(reason: ReportReason | null, note: string) {
  if (reason === null) return false
  if (reason === 'other') return note.trim() !== ''
  return true
}

function ReportDialog({
  target,
  sent,
  onSent,
  onClose,
}: {
  target: ReportTarget
  sent: CaseReport | null
  onSent: (report: CaseReport) => void
  onClose: () => void
}) {
  const [reason, setReason] = useState<ReportReason | null>(sent?.reason ?? null)
  const [note, setNote] = useState(sent?.note ?? '')
  const [sending, setSending] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function send() {
    if (!ready(reason, note)) return
    setSending(true)
    setFailure(null)
    try {
      const result = await requestJson<{report: CaseReport}>('/api/reports', {
        method: 'PUT',
        body: JSON.stringify({...target, reason, note: note.trim() || null}),
      })
      onSent(result.report)
    } catch (error) {
      let message = 'The report was not sent.'
      if (error instanceof Error) message = error.message
      setFailure(message)
      setSending(false)
    }
  }

  return (
    <Dialog
      title="Report this case"
      onClose={onClose}
      footerButtons={[
        {content: 'Cancel', onClick: onClose},
        {
          content: 'Send',
          buttonType: 'primary',
          disabled: !ready(reason, note) || sending,
          onClick: () => void send(),
        },
      ]}
    >
      <RadioGroup name="report-reason" onChange={(value) => setReason(reasons.find((option) => option.value === value)?.value ?? null)}>
        <RadioGroup.Label visuallyHidden>Reason</RadioGroup.Label>
        {reasonsFor(target).map((option) => (
          <FormControl key={option.value}>
            <Radio value={option.value} checked={reason === option.value} />
            <FormControl.Label>{option.label}</FormControl.Label>
          </FormControl>
        ))}
      </RadioGroup>
      <FormControl className="report-note" required={reason === 'other'}>
        <FormControl.Label>Note</FormControl.Label>
        <Textarea block rows={3} maxLength={NOTE_LIMIT} resize="vertical" value={note} onChange={(event) => setNote(event.target.value)} />
      </FormControl>
      {failure && (
        <p className="form-status" role="status">
          {failure}
        </p>
      )}
    </Dialog>
  )
}

/** A quiet flag in a result's top corner. It adds no words to the result, and its colour shows a report was sent. */
export function ReportCase({target, initial}: {target: ReportTarget; initial: CaseReport | null}) {
  const [report, setReport] = useState(initial)
  const [open, setOpen] = useState(false)
  let label = 'Report this case'
  if (report) label = 'Edit your report on this case'

  return (
    <>
      <IconButton
        className="report-case"
        data-sent={report !== null}
        size="small"
        variant="invisible"
        icon={FlagIcon}
        aria-label={label}
        onClick={() => setOpen(true)}
      />
      {open && (
        <ReportDialog
          target={target}
          sent={report}
          onSent={(sent) => {
            setReport(sent)
            setOpen(false)
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  )
}
