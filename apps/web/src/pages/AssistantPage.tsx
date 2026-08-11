import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import type { AssistantChatReply } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { PageHeader } from '@/shared/ui/PageHeader'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  devices?: AssistantChatReply['devices']
  intent?: string
}

const SUGGESTIONS = [
  'Which devices are offline?',
  'Which devices are unhealthy?',
  'List devices',
  'Show open alerts',
] as const

function renderReplyText(text: string) {
  return text.split('\n').map((line, index) => {
    const trimmed = line.trim()
    if (!trimmed) {
      return <br key={`br-${index}`} />
    }
    // Light markdown: **bold** and `code`
    const parts = trimmed.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean)
    return (
      <p key={`line-${index}`} className="assistant-line">
        {parts.map((part, partIndex) => {
          if (part.startsWith('**') && part.endsWith('**')) {
            return <strong key={partIndex}>{part.slice(2, -2)}</strong>
          }
          if (part.startsWith('`') && part.endsWith('`')) {
            return <code key={partIndex}>{part.slice(1, -1)}</code>
          }
          return <span key={partIndex}>{part}</span>
        })}
      </p>
    )
  })
}

export function AssistantPage() {
  const { assistant } = useServices()
  const listId = useId()
  const bottomRef = useRef<HTMLDivElement | null>(null)
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      text:
        'Ask about your fleet. I answer from live device and alert data only — not a generative LLM (out of scope until a provider is chosen).',
      intent: 'welcome',
    },
  ])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, pending])

  async function send(raw: string) {
    const text = raw.trim()
    if (!text || pending) return

    setError(null)
    setInput('')
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text,
    }
    setMessages((prev) => [...prev, userMsg])
    setPending(true)

    const result = await assistant.chat(text)
    setPending(false)

    if (!result.ok) {
      setError(result.error.message)
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          text: `Sorry — ${result.error.message}`,
          intent: 'error',
        },
      ])
      return
    }

    setMessages((prev) => [
      ...prev,
      {
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: result.data.reply,
        devices: result.data.devices,
        intent: result.data.intent,
      },
    ])
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(input)
  }

  return (
    <div className="assistant-page">
      <PageHeader
        title="Assistant"
        description="Data-backed fleet Q&A from devices and alerts. Not a generative LLM — that stays out of scope until a provider is chosen."
      />

      <div className="assistant-suggestions" role="group" aria-label="Suggested questions">
        {SUGGESTIONS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="filter-chip"
            disabled={pending}
            onClick={() => void send(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      <section className="panel assistant-panel" aria-labelledby={listId}>
        <div className="panel__header">
          <div>
            <h2 id={listId} className="panel__title">
              Chat
            </h2>
            <p className="panel__subtitle">Session memory only — cleared on refresh.</p>
          </div>
        </div>

        <div className="assistant-thread" role="log" aria-live="polite">
          {messages.map((message) => (
            <article
              key={message.id}
              className={`assistant-bubble assistant-bubble--${message.role}`}
            >
              <div className="assistant-bubble__role">
                {message.role === 'user' ? 'You' : 'Assistant'}
              </div>
              <div className="assistant-bubble__body">{renderReplyText(message.text)}</div>
              {message.devices && message.devices.length > 0 ? (
                <ul className="assistant-links">
                  {message.devices.map((device) => (
                    <li key={device.id}>
                      <Link to={device.path}>{device.name}</Link>
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          ))}
          {pending ? (
            <p className="assistant-pending" role="status">
              Thinking…
            </p>
          ) : null}
          <div ref={bottomRef} />
        </div>

        {error ? (
          <div className="auth-error" role="alert">
            {error}
          </div>
        ) : null}

        <form className="assistant-composer" onSubmit={onSubmit}>
          <label className="sr-only" htmlFor="assistant-input">
            Message
          </label>
          <textarea
            id="assistant-input"
            className="assistant-input"
            rows={2}
            value={input}
            disabled={pending}
            placeholder="Ask about offline devices, alerts, or a device status…"
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                void send(input)
              }
            }}
          />
          <button type="submit" className="btn btn--primary" disabled={pending || !input.trim()}>
            Send
          </button>
        </form>
      </section>
    </div>
  )
}
