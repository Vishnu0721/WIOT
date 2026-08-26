import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import type { Device } from '@/domain/types'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'

type FreeCpuAction = 'suspend' | 'stop' | 'kill'

interface ModalShellProps {
  title: string
  device: Device
  onClose: () => void
  children: ReactNode
  footer: ReactNode
}

function ModalShell({ title, device, onClose, children, footer }: ModalShellProps) {
  const titleId = useId()
  const panelRef = useRef<HTMLDivElement | null>(null)
  const label = getDeviceLabel(device)

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    panelRef.current?.querySelector<HTMLElement>('input,select,textarea,button')?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return createPortal(
    <div
      className="cmd-modal"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        ref={panelRef}
        className="cmd-modal__panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <header className="cmd-modal__header">
          <h2 id={titleId} className="cmd-modal__title">
            {title}
          </h2>
          <p className="cmd-modal__sub" title={label.technicalId}>
            Device: {label.displayName}
          </p>
        </header>
        <div className="cmd-modal__body">{children}</div>
        <footer className="cmd-modal__footer">{footer}</footer>
      </div>
    </div>,
    document.body,
  )
}

/** Same shell + footer as Free CPU — confirmation only (no extra fields). */
export function ConfirmCommandModal({
  device,
  title,
  message,
  busy,
  onClose,
  onConfirm,
}: {
  device: Device
  title: string
  message: string
  busy: boolean
  onClose: () => void
  onConfirm: () => void
}) {
  return (
    <ModalShell
      title={title}
      device={device}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={onConfirm}
          >
            {busy ? 'Sending…' : 'Send'}
          </button>
        </>
      }
    >
      <p className="cmd-modal__message">{message}</p>
    </ModalShell>
  )
}

export interface OtaFormValues {
  version: string
  url: string
  sha256: string
}

export function OtaCommandModal({
  device,
  busy,
  onClose,
  onSubmit,
}: {
  device: Device
  busy: boolean
  onClose: () => void
  onSubmit: (values: OtaFormValues) => void
}) {
  const [version, setVersion] = useState('1.0.0')
  const [url, setUrl] = useState('')
  const [sha256, setSha256] = useState('')
  const [error, setError] = useState<string | null>(null)

  return (
    <ModalShell
      title="OTA update"
      device={device}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={() => {
              const values = {
                version: version.trim(),
                url: url.trim(),
                sha256: sha256.trim(),
              }
              if (!values.version || !values.url || !values.sha256) {
                setError('Version, HTTPS URL, and SHA-256 are required.')
                return
              }
              onSubmit(values)
            }}
          >
            {busy ? 'Sending…' : 'Queue OTA'}
          </button>
        </>
      }
    >
      {error ? (
        <p className="cmd-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      <label className="field">
        <span className="field__label">Version</span>
        <input
          className="field__control"
          value={version}
          onChange={(e) => setVersion(e.target.value)}
          placeholder="1.2.3"
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">Package URL (HTTPS)</span>
        <input
          className="field__control"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://…"
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">SHA-256</span>
        <input
          className="field__control"
          value={sha256}
          onChange={(e) => setSha256(e.target.value)}
          placeholder="64 hex chars"
          disabled={busy}
        />
      </label>
    </ModalShell>
  )
}

export function ShellCommandModal({
  device,
  busy,
  onClose,
  onSubmit,
}: {
  device: Device
  busy: boolean
  onClose: () => void
  onSubmit: (target: string, args: string) => void
}) {
  const [target, setTarget] = useState('')
  const [args, setArgs] = useState('')
  const [error, setError] = useState<string | null>(null)

  return (
    <ModalShell
      title="Execute shell"
      device={device}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={() => {
              const t = target.trim()
              if (!t) {
                setError('Allow-listed target is required.')
                return
              }
              onSubmit(t, args.trim())
            }}
          >
            {busy ? 'Sending…' : 'Send'}
          </button>
        </>
      }
    >
      {error ? (
        <p className="cmd-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      <label className="field">
        <span className="field__label">Target (allow-listed)</span>
        <input
          className="field__control"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">Args (optional)</span>
        <input
          className="field__control"
          value={args}
          onChange={(e) => setArgs(e.target.value)}
          disabled={busy}
        />
      </label>
    </ModalShell>
  )
}

export function StartProcessModal({
  device,
  busy,
  onClose,
  onSubmit,
}: {
  device: Device
  busy: boolean
  onClose: () => void
  onSubmit: (executable: string, args: string) => void
}) {
  const [executable, setExecutable] = useState('')
  const [args, setArgs] = useState('')
  const [error, setError] = useState<string | null>(null)

  return (
    <ModalShell
      title="Start process"
      device={device}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={() => {
              const exe = executable.trim()
              if (!exe) {
                setError('Allow-listed executable is required.')
                return
              }
              onSubmit(exe, args.trim())
            }}
          >
            {busy ? 'Sending…' : 'Send'}
          </button>
        </>
      }
    >
      {error ? (
        <p className="cmd-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      <label className="field">
        <span className="field__label">Executable (allow-listed)</span>
        <input
          className="field__control"
          value={executable}
          onChange={(e) => setExecutable(e.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">Args (optional)</span>
        <input
          className="field__control"
          value={args}
          onChange={(e) => setArgs(e.target.value)}
          disabled={busy}
        />
      </label>
    </ModalShell>
  )
}

export function FreeCpuModal({
  device,
  busy,
  onClose,
  onSubmit,
}: {
  device: Device
  busy: boolean
  onClose: () => void
  onSubmit: (threshold: number, limit: number, action: FreeCpuAction) => void
}) {
  const [threshold, setThreshold] = useState('90')
  const [limit, setLimit] = useState('3')
  const [action, setAction] = useState<FreeCpuAction>('suspend')
  const [error, setError] = useState<string | null>(null)

  return (
    <ModalShell
      title="Free CPU"
      device={device}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={() => {
              const t = Number(threshold)
              const lim = Number(limit)
              if (!Number.isFinite(t) || t < 1 || t > 100) {
                setError('Threshold must be between 1 and 100.')
                return
              }
              if (!Number.isFinite(lim) || lim < 1) {
                setError('Limit must be a positive number.')
                return
              }
              onSubmit(t, lim, action)
            }}
          >
            {busy ? 'Sending…' : 'Send'}
          </button>
        </>
      }
    >
      {error ? (
        <p className="cmd-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      <label className="field">
        <span className="field__label">CPU threshold %</span>
        <input
          className="field__control"
          value={threshold}
          onChange={(e) => setThreshold(e.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">Process limit</span>
        <input
          className="field__control"
          value={limit}
          onChange={(e) => setLimit(e.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field">
        <span className="field__label">Action</span>
        <select
          className="field__control"
          value={action}
          onChange={(e) => setAction(e.target.value as FreeCpuAction)}
          disabled={busy}
        >
          <option value="suspend">Suspend</option>
          <option value="stop">Stop</option>
          <option value="kill">Kill</option>
        </select>
      </label>
    </ModalShell>
  )
}
