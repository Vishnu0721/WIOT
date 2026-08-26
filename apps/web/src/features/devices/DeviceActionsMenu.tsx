import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
} from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import {
  CommandType,
  DevicePlatform,
  type Device,
  type QueueCommandInput,
} from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useMediaQuery } from '@/shared/hooks/useMediaQuery'
import { queueDeviceCommand } from '@/shared/lib/queueDeviceCommand'
import {
  ConfirmCommandModal,
  FreeCpuModal,
  OtaCommandModal,
  ShellCommandModal,
  StartProcessModal,
} from '@/features/devices/deviceCommandModals'

type FlyoutId = 'webhook' | 'webhook-more' | 'more' | null
type ModalId = 'ota' | 'shell' | 'start' | 'free_cpu' | null

interface PendingConfirm {
  title: string
  message: string
  input: QueueCommandInput
  resultTitle: string
}

interface DeviceActionsMenuProps {
  device: Device
  open: boolean
  busy: boolean
  canManage: boolean
  onToggle: () => void
  onClose: () => void
  onEdit: () => void
  onDelete: () => void
  onFeedback: (message: string, kind: 'ok' | 'error') => void
}

export function DeviceActionsMenu({
  device,
  open,
  busy,
  canManage,
  onToggle,
  onClose,
  onEdit,
  onDelete,
  onFeedback,
}: DeviceActionsMenuProps) {
  const navigate = useNavigate()
  const { devices } = useServices()
  const coarsePointer = useMediaQuery('(hover: none), (pointer: coarse)')
  const rootRef = useRef<HTMLDivElement | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)
  const menuRef = useRef<HTMLDivElement | null>(null)
  const webhookFlyoutRef = useRef<HTMLDivElement | null>(null)
  const webhookMoreRef = useRef<HTMLDivElement | null>(null)
  const moreFlyoutRef = useRef<HTMLDivElement | null>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const hoverTimer = useRef<number | null>(null)

  const [flyout, setFlyout] = useState<FlyoutId>(null)
  const [modal, setModal] = useState<ModalId>(null)
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(
    null,
  )
  const [cmdBusy, setCmdBusy] = useState(false)
  const [menuPos, setMenuPos] = useState({
    top: 0,
    left: 0,
    maxHeight: 0,
    ready: false,
  })
  const [webhookPos, setWebhookPos] = useState({ top: 0, left: 0, ready: false })
  const [webhookMorePos, setWebhookMorePos] = useState({
    top: 0,
    left: 0,
    ready: false,
  })
  const [morePos, setMorePos] = useState({ top: 0, left: 0, ready: false })

  const menuBusy = busy || cmdBusy
  const isWindows = device.platform === DevicePlatform.Windows

  useEffect(() => {
    if (!open) {
      setFlyout(null)
      if (hoverTimer.current != null) {
        window.clearTimeout(hoverTimer.current)
        hoverTimer.current = null
      }
    }
  }, [open])

  useLayoutEffect(() => {
    if (!open) {
      setMenuPos((prev) => (prev.ready ? { ...prev, ready: false } : prev))
      return
    }

    const GAP = 4
    const PAD = 8
    const MIN_WIDTH = 184
    let cancelled = false

    function updatePosition() {
      if (cancelled) return
      const trigger = triggerRef.current
      const menu = menuRef.current
      if (!trigger) return
      if (!menu) {
        requestAnimationFrame(updatePosition)
        return
      }

      const rect = trigger.getBoundingClientRect()
      const viewport = window.visualViewport
      const vw = viewport?.width ?? window.innerWidth
      const vh = viewport?.height ?? window.innerHeight
      const vx = viewport?.offsetLeft ?? 0
      const vy = viewport?.offsetTop ?? 0
      const menuWidth = Math.max(menu.offsetWidth, MIN_WIDTH)
      const naturalHeight = Math.max(menu.scrollHeight, 1)
      const maxHeight = Math.min(naturalHeight, Math.max(72, vh - PAD * 2))

      const spaceBelow = vy + vh - rect.bottom - GAP - PAD
      const spaceAbove = rect.top - vy - GAP - PAD
      const openUp = maxHeight > spaceBelow && spaceAbove >= spaceBelow

      let top = openUp ? rect.top - GAP - maxHeight : rect.bottom + GAP
      const minTop = vy + PAD
      const maxTop = vy + vh - PAD - maxHeight
      top = Math.min(Math.max(minTop, top), Math.max(minTop, maxTop))

      let left = rect.right - menuWidth
      const minLeft = vx + PAD
      const maxLeft = vx + vw - PAD - menuWidth
      left = Math.min(Math.max(minLeft, left), Math.max(minLeft, maxLeft))

      setMenuPos((prev) => {
        if (
          prev.ready &&
          prev.top === top &&
          prev.left === left &&
          prev.maxHeight === maxHeight
        ) {
          return prev
        }
        return { top, left, maxHeight, ready: true }
      })
    }

    updatePosition()
    const menu = menuRef.current
    const observer = menu ? new ResizeObserver(updatePosition) : null
    if (menu && observer) observer.observe(menu)

    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    window.visualViewport?.addEventListener('resize', updatePosition)
    window.visualViewport?.addEventListener('scroll', updatePosition)
    return () => {
      cancelled = true
      observer?.disconnect()
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
      window.visualViewport?.removeEventListener('resize', updatePosition)
      window.visualViewport?.removeEventListener('scroll', updatePosition)
    }
  }, [open])

  useLayoutEffect(() => {
    if (!open || !flyout) return

    function placeBeside(
      anchor: HTMLElement | null,
      panel: HTMLDivElement | null,
      setPos: (value: { top: number; left: number; ready: boolean }) => void,
    ) {
      if (!anchor || !panel) return

      const PAD = 8
      const GAP = 4
      const rect = anchor.getBoundingClientRect()
      const panelWidth = Math.max(panel.offsetWidth, 168)
      const panelHeight = Math.max(panel.offsetHeight, 40)
      const vw = window.innerWidth
      const vh = window.innerHeight

      let left = rect.left - panelWidth - GAP
      if (left < PAD) left = rect.right + GAP
      left = Math.min(Math.max(PAD, left), vw - PAD - panelWidth)

      let top = rect.top
      if (top + panelHeight > vh - PAD) {
        top = Math.max(PAD, vh - PAD - panelHeight)
      }

      setPos({ top, left, ready: true })
    }

    function updateFlyouts() {
      if (flyout === 'webhook' || flyout === 'webhook-more') {
        const anchor = menuRef.current?.querySelector(
          '[data-flyout-anchor="webhook"]',
        )
        placeBeside(
          anchor instanceof HTMLElement ? anchor : null,
          webhookFlyoutRef.current,
          setWebhookPos,
        )
      }
      if (flyout === 'webhook-more') {
        const anchor = webhookFlyoutRef.current?.querySelector(
          '[data-flyout-anchor="webhook-more"]',
        )
        placeBeside(
          anchor instanceof HTMLElement ? anchor : null,
          webhookMoreRef.current,
          setWebhookMorePos,
        )
      }
      if (flyout === 'more') {
        const anchor = menuRef.current?.querySelector(
          '[data-flyout-anchor="more"]',
        )
        placeBeside(
          anchor instanceof HTMLElement ? anchor : null,
          moreFlyoutRef.current,
          setMorePos,
        )
      }
    }

    const frame = requestAnimationFrame(updateFlyouts)
    window.addEventListener('resize', updateFlyouts)
    window.addEventListener('scroll', updateFlyouts, true)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('resize', updateFlyouts)
      window.removeEventListener('scroll', updateFlyouts, true)
    }
  }, [open, flyout])

  useEffect(() => {
    if (!open) return

    function onPointerDown(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) {
        onCloseRef.current()
        return
      }
      if (
        rootRef.current?.contains(target) ||
        menuRef.current?.contains(target) ||
        webhookFlyoutRef.current?.contains(target) ||
        webhookMoreRef.current?.contains(target) ||
        moreFlyoutRef.current?.contains(target)
      ) {
        return
      }
      if (target instanceof Element && target.closest('.cmd-modal')) {
        return
      }
      onCloseRef.current()
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      if (pendingConfirm || modal) return
      if (flyout === 'webhook-more') {
        setFlyout('webhook')
        return
      }
      if (flyout) {
        setFlyout(null)
        return
      }
      onCloseRef.current()
    }

    document.addEventListener('pointerdown', onPointerDown, true)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown, true)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open, flyout, modal, pendingConfirm])

  function clearHoverTimer() {
    if (hoverTimer.current != null) {
      window.clearTimeout(hoverTimer.current)
      hoverTimer.current = null
    }
  }

  function openFlyout(next: FlyoutId) {
    clearHoverTimer()
    setFlyout(next)
  }

  function scheduleCloseFlyout() {
    if (coarsePointer) return
    clearHoverTimer()
    hoverTimer.current = window.setTimeout(() => setFlyout(null), 320)
  }

  function runItem(event: MouseEvent<HTMLButtonElement>, action: () => void) {
    event.preventDefault()
    event.stopPropagation()
    onClose()
    action()
  }

  async function sendCommand(input: QueueCommandInput, title: string) {
    setCmdBusy(true)
    const result = await queueDeviceCommand(devices, device.id, input, title)
    setCmdBusy(false)
    onFeedback(result.userMessage, result.ok ? 'ok' : 'error')
    if (result.ok) {
      setModal(null)
      setPendingConfirm(null)
      onClose()
    }
  }

  function askConfirm(next: PendingConfirm) {
    setFlyout(null)
    onClose()
    setPendingConfirm(next)
  }

  function openFormModal(id: ModalId) {
    setFlyout(null)
    onClose()
    setModal(id)
  }

  const menu = open
    ? createPortal(
        <div
          ref={menuRef}
          className="kebab__menu kebab__menu--portal"
          role="menu"
          style={{
            top: menuPos.top,
            left: menuPos.left,
            maxHeight: menuPos.maxHeight || undefined,
            visibility: menuPos.ready ? 'visible' : 'hidden',
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          {canManage ? (
            <>
              <button
                type="button"
                className="kebab__item"
                role="menuitem"
                disabled={menuBusy}
                onClick={(event) => runItem(event, onEdit)}
              >
                Edit
              </button>
              <button
                type="button"
                className="kebab__item kebab__item--danger"
                role="menuitem"
                disabled={menuBusy}
                onClick={(event) => runItem(event, onDelete)}
              >
                Remove
              </button>

              <button
                type="button"
                className="kebab__item kebab__item--submenu"
                role="menuitem"
                data-flyout-anchor="webhook"
                disabled={menuBusy}
                aria-haspopup="menu"
                aria-expanded={flyout === 'webhook' || flyout === 'webhook-more'}
                onMouseEnter={() => {
                  if (!coarsePointer) openFlyout('webhook')
                }}
                onMouseLeave={scheduleCloseFlyout}
                onClick={(event) => {
                  event.preventDefault()
                  event.stopPropagation()
                  if (coarsePointer) {
                    setFlyout((current) =>
                      current === 'webhook' || current === 'webhook-more'
                        ? null
                        : 'webhook',
                    )
                  } else {
                    openFlyout('webhook')
                  }
                }}
              >
                Webhook
                <span className="kebab__chevron" aria-hidden="true">
                  ›
                </span>
              </button>
            </>
          ) : null}

          <button
            type="button"
            className="kebab__item kebab__item--submenu"
            role="menuitem"
            data-flyout-anchor="more"
            disabled={menuBusy}
            aria-haspopup="menu"
            aria-expanded={flyout === 'more'}
            onMouseEnter={() => {
              if (!coarsePointer) openFlyout('more')
            }}
            onMouseLeave={scheduleCloseFlyout}
            onClick={(event) => {
              event.preventDefault()
              event.stopPropagation()
              if (coarsePointer) {
                setFlyout((current) => (current === 'more' ? null : 'more'))
              } else {
                openFlyout('more')
              }
            }}
          >
            More
            <span className="kebab__chevron" aria-hidden="true">
              ›
            </span>
          </button>
        </div>,
        document.body,
      )
    : null

  const webhookFlyout =
    open && canManage && (flyout === 'webhook' || flyout === 'webhook-more')
      ? createPortal(
          <div
            ref={webhookFlyoutRef}
            className="kebab__flyout"
            role="menu"
            style={{
              top: webhookPos.top,
              left: webhookPos.left,
              visibility: webhookPos.ready ? 'visible' : 'hidden',
            }}
            onPointerDown={(event) => event.stopPropagation()}
            onMouseEnter={() => openFlyout(flyout === 'webhook-more' ? 'webhook-more' : 'webhook')}
            onMouseLeave={scheduleCloseFlyout}
          >
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                askConfirm({
                  title: 'Restart device',
                  message:
                    'The agent will schedule a reboot for this device. Continue?',
                  input: { type: CommandType.Restart },
                  resultTitle: 'Restart device',
                })
              }}
            >
              Restart
            </button>
            {isWindows ? (
              <button
                type="button"
                className="kebab__item"
                role="menuitem"
                disabled={menuBusy}
                onClick={(event) => {
                  event.preventDefault()
                  event.stopPropagation()
                  askConfirm({
                    title: 'Reset RDP',
                    message:
                      'Restart Remote Desktop on this Windows device? Requires agent allow-list for rdp_reset.',
                    input: { type: CommandType.RdpReset },
                    resultTitle: 'Reset RDP service',
                  })
                }}
              >
                RDP
              </button>
            ) : null}
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                openFormModal('ota')
              }}
            >
              OTA
            </button>
            <button
              type="button"
              className="kebab__item kebab__item--submenu"
              role="menuitem"
              data-flyout-anchor="webhook-more"
              disabled={menuBusy}
              aria-haspopup="menu"
              aria-expanded={flyout === 'webhook-more'}
              onMouseEnter={() => {
                if (!coarsePointer) openFlyout('webhook-more')
              }}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                openFlyout('webhook-more')
              }}
            >
              More
              <span className="kebab__chevron" aria-hidden="true">
                ›
              </span>
            </button>
          </div>,
          document.body,
        )
      : null

  const webhookMoreFlyout =
    open && canManage && flyout === 'webhook-more'
      ? createPortal(
          <div
            ref={webhookMoreRef}
            className="kebab__flyout"
            role="menu"
            style={{
              top: webhookMorePos.top,
              left: webhookMorePos.left,
              visibility: webhookMorePos.ready ? 'visible' : 'hidden',
            }}
            onPointerDown={(event) => event.stopPropagation()}
            onMouseEnter={() => openFlyout('webhook-more')}
            onMouseLeave={scheduleCloseFlyout}
          >
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                askConfirm({
                  title: 'Shut down',
                  message:
                    'The agent will schedule a full system shutdown. Continue?',
                  input: { type: CommandType.Shutdown },
                  resultTitle: 'Shut down',
                })
              }}
            >
              Shutdown
            </button>
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                openFormModal('shell')
              }}
            >
              Execute shell
            </button>
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                openFormModal('start')
              }}
            >
              Start process
            </button>
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              disabled={menuBusy}
              onClick={(event) => {
                event.preventDefault()
                event.stopPropagation()
                openFormModal('free_cpu')
              }}
            >
              Free CPU
            </button>
            <div className="kebab__sep" role="separator" />
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              onClick={(event) =>
                runItem(event, () =>
                  navigate(
                    `/devices/${encodeURIComponent(device.id)}/webhook`,
                  ),
                )
              }
            >
              Full webhook page
            </button>
          </div>,
          document.body,
        )
      : null

  const moreFlyout =
    open && flyout === 'more'
      ? createPortal(
          <div
            ref={moreFlyoutRef}
            className="kebab__flyout"
            role="menu"
            style={{
              top: morePos.top,
              left: morePos.left,
              visibility: morePos.ready ? 'visible' : 'hidden',
            }}
            onPointerDown={(event) => event.stopPropagation()}
            onMouseEnter={() => openFlyout('more')}
            onMouseLeave={scheduleCloseFlyout}
          >
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              onClick={(event) =>
                runItem(event, () =>
                  navigate(`/devices/${encodeURIComponent(device.id)}`),
                )
              }
            >
              Actions
            </button>
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              onClick={(event) => runItem(event, () => navigate('/alerts'))}
            >
              Alerts
            </button>
            <button
              type="button"
              className="kebab__item"
              role="menuitem"
              onClick={(event) => runItem(event, () => navigate('/settings'))}
            >
              Settings
            </button>
          </div>,
          document.body,
        )
      : null

  return (
    <div className="kebab" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="kebab__trigger"
        aria-label={`Actions for ${device.name}`}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={menuBusy}
        onClick={(event) => {
          event.stopPropagation()
          onToggle()
        }}
      >
        <span className="kebab__dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
      </button>
      {menu}
      {webhookFlyout}
      {webhookMoreFlyout}
      {moreFlyout}

      {pendingConfirm ? (
        <ConfirmCommandModal
          device={device}
          title={pendingConfirm.title}
          message={pendingConfirm.message}
          busy={cmdBusy}
          onClose={() => setPendingConfirm(null)}
          onConfirm={() => {
            void sendCommand(pendingConfirm.input, pendingConfirm.resultTitle)
          }}
        />
      ) : null}

      {modal === 'ota' ? (
        <OtaCommandModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(values) => {
            void sendCommand(
              {
                type: CommandType.Ota,
                otaVersion: values.version,
                otaUrl: values.url,
                otaSha256: values.sha256,
              },
              'OTA update',
            )
          }}
        />
      ) : null}
      {modal === 'shell' ? (
        <ShellCommandModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(target, args) => {
            askConfirm({
              title: 'Execute shell',
              message: `Run allow-listed diagnostic “${target}” on this device?`,
              input: {
                type: CommandType.ExecuteShell,
                shellTarget: target,
                shellArgs: args || undefined,
              },
              resultTitle: `Shell · ${target}`,
            })
            setModal(null)
          }}
        />
      ) : null}
      {modal === 'start' ? (
        <StartProcessModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(executable, args) => {
            askConfirm({
              title: 'Start process',
              message: `Launch allow-listed “${executable}” on this device?`,
              input: {
                type: CommandType.StartProcess,
                processExecutable: executable,
                processArgs: args || undefined,
              },
              resultTitle: `Start · ${executable}`,
            })
            setModal(null)
          }}
        />
      ) : null}
      {modal === 'free_cpu' ? (
        <FreeCpuModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(threshold, limit, action) => {
            void sendCommand(
              {
                type: CommandType.FreeCpu,
                freeCpuThreshold: threshold,
                freeCpuLimit: limit,
                freeCpuAction: action,
              },
              `Free CPU · ${action}`,
            )
          }}
        />
      ) : null}
    </div>
  )
}
