import { useState } from 'react'
import { callApi } from './api'

// The only place in the app that submits a leave request, and only when the user clicks.
export default function Proposal({ proposal, onSubmitted, isChatBusy }) {
  const [status, setStatus] = useState('ready') // 'ready' | 'sending' | 'submitted'
  const [error, setError] = useState('')

  async function confirm() {
    setStatus('sending')
    setError('')
    try {
      const { leave_type, start_date, end_date } = proposal
      const saved = await callApi('/employees/me/leave-requests', {
        leave_type,
        start_date,
        end_date,
      })
      setStatus('submitted')
      onSubmitted(saved)
    } catch (err) {
      setStatus('ready')
      setError(err.message)
    }
  }

  return (
    <div className="proposal">
      <p>
        <strong>{proposal.leave_type} leave</strong>, {proposal.start_date} to {proposal.end_date}
      </p>
      <p>
        Uses {proposal.days} working {proposal.days === 1 ? 'day' : 'days'}. You would have{' '}
        {proposal.remaining_after} left.
      </p>
      <button type="button" onClick={confirm} disabled={status !== 'ready' || isChatBusy}>
        {status === 'submitted' ? 'Submitted' : 'Confirm request'}
      </button>
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  )
}
