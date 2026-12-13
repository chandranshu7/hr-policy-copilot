import { useCallback, useEffect, useState } from 'react'
import { callApi } from './api'
import Chat from './Chat'
import MyLeave from './MyLeave'

// App owns the leave data because both children need it: MyLeave shows it, and Chat asks for a
// reload after a request is submitted. In React this is called "lifting state up".
export default function App() {
  const [balance, setBalance] = useState(null)
  const [requests, setRequests] = useState([])
  const [error, setError] = useState('')

  // useCallback keeps this the same function between renders, so the effect below runs once.
  const loadLeave = useCallback(async () => {
    try {
      const [newBalance, newRequests] = await Promise.all([
        callApi('/employees/me/leave-balance'),
        callApi('/employees/me/leave-requests'),
      ])
      setBalance(newBalance)
      setRequests(newRequests)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  // Runs after the first render: load the data when the page opens.
  useEffect(() => {
    loadLeave()
  }, [loadLeave])

  return (
    <div className="page">
      <header>
        <h1>HR Policy Copilot</h1>
        <p>Maplecrest Financial (a fictional company)</p>
      </header>
      <main>
        <Chat onSubmitted={loadLeave} />
        <MyLeave balance={balance} requests={requests} error={error} />
      </main>
    </div>
  )
}
