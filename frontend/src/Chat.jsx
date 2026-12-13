import { useEffect, useRef, useState } from 'react'
import { callApi } from './api'
import Proposal from './Proposal'

const EXAMPLES = [
  'Can I carry over unused vacation?',
  'What is the hotel limit in Toronto?',
  'How many vacation days do I have left?',
]

export default function Chat({ onSubmitted }) {
  // Each message is { role, content } plus, for answers, { citations, proposals }.
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [isWaiting, setIsWaiting] = useState(false)
  const [error, setError] = useState('')
  const bottomRef = useRef(null)

  // Scroll to the newest message whenever the list changes.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'nearest' })
  }, [messages, isWaiting, error])

  async function send(text) {
    const question = text.trim()
    if (!question || isWaiting) return

    const history = [...messages, { role: 'user', content: question }]
    setMessages(history)
    setDraft('')
    setError('')
    setIsWaiting(true)
    try {
      // The server keeps no chat history, so we send the whole conversation every time.
      const reply = await callApi('/chat', {
        messages: history.map(({ role, content }) => ({ role, content })),
      })
      setMessages([
        ...history,
        {
          role: 'assistant',
          content: reply.answer,
          citations: reply.citations,
          proposals: reply.proposals,
        },
      ])
    } catch (err) {
      // Put the question back in the box so the user can retry without retyping it.
      setMessages(messages)
      setDraft(question)
      setError(err.message)
    } finally {
      setIsWaiting(false)
    }
  }

  function handleSubmitted(request) {
    // Added to the chat so the assistant also knows about it in the next question.
    const content = `Submitted: ${request.leave_type} leave, ${request.start_date} to ${request.end_date}. It is now ${request.status}.`
    setMessages((current) => [...current, { role: 'assistant', content }])
    onSubmitted()
  }

  return (
    <section className="panel chat" aria-label="Chat">
      <div className="messages" aria-live="polite">
        {messages.length === 0 && (
          <div className="empty">
            <p>Ask about a policy, or ask me to book time off.</p>
            {EXAMPLES.map((example) => (
              <button key={example} type="button" className="example" onClick={() => send(example)}>
                {example}
              </button>
            ))}
          </div>
        )}

        {messages.map((message, index) => (
          <div key={index} className={`message ${message.role}`}>
            <p>{message.content}</p>
            {message.proposals?.map((proposal) => (
              <Proposal
                key={proposal.start_date}
                proposal={proposal}
                onSubmitted={handleSubmitted}
                isChatBusy={isWaiting}
              />
            ))}
            {message.citations?.map((citation) => (
              <details key={citation.ref}>
                <summary>{citation.ref}</summary>
                <strong>{citation.title}</strong>
                <p>{citation.text.replaceAll('**', '')}</p>
              </details>
            ))}
          </div>
        ))}

        {isWaiting && <p className="status">Checking the policies…</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault() // stop the browser from reloading the page
          send(draft)
        }}
      >
        <input
          aria-label="Your question"
          placeholder="Ask a question"
          value={draft}
          maxLength={8000}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" disabled={isWaiting || !draft.trim()}>Send</button>
      </form>
    </section>
  )
}
