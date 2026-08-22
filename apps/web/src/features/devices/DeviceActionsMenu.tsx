import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
} from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import type { Device } from '@/domain/types'
import { PORTAL_PAGES } from '@/shared/lib/primaryNav'

interface DeviceActionsMenuProps {
  device: Device
  open: boolean
  busy: boolean
  canManage: boolean
  onToggle: () => void
  onClose: () => void
  onEdit: () => void
  onDelete: () => void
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
}: DeviceActionsMenuProps) {
  const navigate = useNavigate()
  const rootRef = useRef<HTMLDivElement | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)
  const menuRef = useRef<HTMLDivElement | null>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const [menuPos, setMenuPos] = useState({
    top: 0,
    left: 0,
    maxHeight: 0,
    ready: false,
  })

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

  useEffect(() => {
    if (!open) return

    function onPointerDown(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) {
        onCloseRef.current()
        return
      }
      if (rootRef.current?.contains(target) || menuRef.current?.contains(target)) {
        return
      }
      if (target instanceof Element && target.closest('.kebab__menu')) {
        return
      }
      onCloseRef.current()
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onCloseRef.current()
    }

    document.addEventListener('pointerdown', onPointerDown, true)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown, true)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  function runItem(event: MouseEvent<HTMLButtonElement>, action: () => void) {
    event.preventDefault()
    event.stopPropagation()
    onClose()
    action()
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
                disabled={busy}
                onClick={(event) => runItem(event, onEdit)}
              >
                Edit
              </button>
              <button
                type="button"
                className="kebab__item kebab__item--danger"
                role="menuitem"
                disabled={busy}
                onClick={(event) => runItem(event, onDelete)}
              >
                Delete
              </button>
              <button
                type="button"
                className="kebab__item"
                role="menuitem"
                disabled={busy}
                onClick={(event) =>
                  runItem(event, () =>
                    navigate(
                      `/devices/${encodeURIComponent(device.id)}/webhook`,
                    ),
                  )
                }
              >
                Webhook
              </button>
              <div className="kebab__sep" role="separator" />
            </>
          ) : null}
          {PORTAL_PAGES.map((item) => (
            <button
              key={item.to}
              type="button"
              className="kebab__item"
              role="menuitem"
              onClick={(event) => runItem(event, () => navigate(item.to))}
            >
              {item.label}
            </button>
          ))}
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
        disabled={busy}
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
    </div>
  )
}
