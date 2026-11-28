import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { EN, HI } from '../intake/strings'
import { FollowUpHistory, FollowUpTurn, SpeechControls, type InterviewTurn } from './FollowUpTurn'

const TURN: InterviewTurn = {
  turn_id: 't1',
  seq: 1,
  question: 'How bad is the pain from 0 to 10?',
  choices: ['0–3', '4–6', '7–10'],
  language: 'en',
}

function renderTurn(overrides: Partial<Parameters<typeof FollowUpTurn>[0]> = {}) {
  const onAnswer = vi.fn()
  const onModeChange = vi.fn()
  render(
    <FollowUpTurn
      turn={TURN}
      language="en"
      t={EN}
      token="tok"
      speech={null}
      voiceAllowed={false}
      mode="type"
      onModeChange={onModeChange}
      disabled={false}
      saving={false}
      error={null}
      onVoiceBusyChange={vi.fn()}
      onAnswer={onAnswer}
      {...overrides}
    />,
  )
  return { onAnswer, onModeChange, user: userEvent.setup() }
}

describe('FollowUpTurn', () => {
  it('shows the question as a bubble with the "not a doctor" label and focuses it', () => {
    renderTurn()
    expect(screen.getByRole('heading', { name: TURN.question })).toHaveFocus()
    expect(screen.getByText(EN.chatNotADoctor)).toBeInTheDocument()
  })

  it('posts a tapped choice', async () => {
    const { onAnswer, user } = renderTurn()
    await user.click(screen.getByRole('button', { name: '4–6' }))
    // Story 9: a tapped option also carries its index in the turn's own choices.
    expect(onAnswer).toHaveBeenCalledWith(
      { answer_state: 'answered', value: { choice: '4–6' }, choice_index: 1 },
      null,
    )
  })

  it('asks for an answer before sending an empty "Something else"', async () => {
    const { onAnswer, user } = renderTurn()
    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    expect(screen.getByRole('alert')).toHaveTextContent(EN.answerRequired)
    expect(onAnswer).not.toHaveBeenCalled()
    await user.type(screen.getByRole('textbox', { name: 'Something else' }), ' Comes and goes ')
    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    expect(onAnswer).toHaveBeenCalledWith(
      { answer_state: 'answered', value: { text: 'Comes and goes' } },
      null,
    )
  })

  it('pre-fills an earlier answer when it is being changed', () => {
    renderTurn({
      turn: { ...TURN, choices: [], answer: { answer_state: 'answered', value: { text: 'Sharp' } } },
    })
    expect(screen.getByRole('textbox', { name: 'Your answer' })).toHaveValue('Sharp')
  })

  it('shows the error from the caller', () => {
    renderTurn({ error: EN.interviewSaveFailed })
    expect(screen.getByRole('alert')).toHaveTextContent(EN.interviewSaveFailed)
  })
})

describe('SpeechControls', () => {
  it('shows English only without a second language (en-only Facility)', () => {
    render(
      <SpeechControls
        language="en"
        t={EN}
        muted={false}
        available
        onRepeat={vi.fn()}
        onToggleMute={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Repeat question' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Mute' })).toBeInTheDocument()
    expect(document.querySelector('[lang="hi"]')).toBeNull()
  })

  it('shows Hindi only in a Hindi session, ≥48 px buttons, and a notice without a voice', async () => {
    const onRepeat = vi.fn()
    const onToggleMute = vi.fn()
    render(
      <SpeechControls
        language="hi"
        t={HI}
        muted={false}
        available={false}
        onRepeat={onRepeat}
        onToggleMute={onToggleMute}
      />,
    )
    const repeat = screen.getByRole('button', { name: 'प्रश्न दोबारा सुनें' })
    expect(repeat.className).toMatch(/min-h-14/)
    expect(screen.queryByText('Repeat question')).not.toBeInTheDocument()
    expect(screen.getByText(HI.ttsUnavailable)).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(repeat)
    await user.click(screen.getByRole('button', { name: 'आवाज़ बंद करें' }))
    expect(onRepeat).toHaveBeenCalledTimes(1)
    expect(onToggleMute).toHaveBeenCalledTimes(1)
  })
})

describe('FollowUpHistory', () => {
  it('lists only answered turns, each with a Change button', async () => {
    const onEdit = vi.fn()
    render(
      <FollowUpHistory
        turns={[
          { ...TURN, answer: { answer_state: 'answered', value: { choice: '7–10' } } },
          { ...TURN, turn_id: 't2', question: 'Since when?', answer: { answer_state: 'dont_know', value: null } },
          { ...TURN, turn_id: 't3', question: 'Open question?' },
        ]}
        t={EN}
        disabled={false}
        onEdit={onEdit}
      />,
    )
    expect(screen.getByText('7–10')).toBeInTheDocument()
    expect(screen.getByText('Don’t know')).toBeInTheDocument()
    expect(screen.queryByText('Open question?')).not.toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: `Change: ${TURN.question}` }))
    expect(onEdit).toHaveBeenCalledWith('t1')
  })
})
