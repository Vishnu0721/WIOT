import { useEffect, useRef, useState, type ReactNode } from 'react'

const ANGLES = [-120, -60, 0, 60, 120, 180] as const

type NodeTone = 'ok' | 'warn'

interface DiagramNode {
  id: string
  label: string
  status: string
  tone: NodeTone
  icon: ReactNode
}

function IconLaptop() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M4 6h16a1 1 0 0 1 1 1v8H3V7a1 1 0 0 1 1-1Zm-2 11h20v2H2v-2Z"
      />
    </svg>
  )
}

function IconGateway() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 3 4 9v2h16V9l-8-6Zm-6 10v7h4v-5h4v5h4v-7H6Z"
      />
    </svg>
  )
}

function IconAgent() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 2a4 4 0 0 1 4 4v1h1a3 3 0 0 1 3 3v2h-2v-2a1 1 0 0 0-1-1h-1v2H8v-2H7a1 1 0 0 0-1 1v2H4v-2a3 3 0 0 1 3-3h1V6a4 4 0 0 1 4-4Zm-3 12h6v6H9v-6Z"
      />
    </svg>
  )
}

function IconServer() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M4 3h16a1 1 0 0 1 1 1v5H3V4a1 1 0 0 1 1-1Zm0 8h17v5H3v-5Zm0 7h17v2a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-2Zm3-13.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2Zm0 8a1 1 0 1 0 0 2 1 1 0 0 0 0-2Z"
      />
    </svg>
  )
}

function IconHost() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M4 5h16v10H4V5Zm0 12h16v2H4v-2Zm3-9h2v3H7V8Zm4 0h6v2h-6V8Z"
      />
    </svg>
  )
}

function IconSensor() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8Zm0-6a1 1 0 0 1 1 1v2.06a7 7 0 0 1 5.94 5.94H21a1 1 0 1 1 0 2h-2.06A7 7 0 0 1 13 18.94V21a1 1 0 1 1-2 0v-2.06A7 7 0 0 1 5.06 13H3a1 1 0 1 1 0-2h2.06A7 7 0 0 1 11 5.06V3a1 1 0 0 1 1-1Z"
      />
    </svg>
  )
}

/** Marketing hex nodes — names match fleet / agent portal language. */
const NODES: DiagramNode[] = [
  {
    id: 'laptop',
    label: 'Laptop',
    status: 'Online',
    tone: 'ok',
    icon: <IconLaptop />,
  },
  {
    id: 'gateway',
    label: 'Gateway',
    status: 'Online',
    tone: 'ok',
    icon: <IconGateway />,
  },
  {
    id: 'agent',
    label: 'Agent',
    status: 'Warning',
    tone: 'warn',
    icon: <IconAgent />,
  },
  {
    id: 'server',
    label: 'Server',
    status: 'Online',
    tone: 'ok',
    icon: <IconServer />,
  },
  {
    id: 'host',
    label: 'Host',
    status: 'Online',
    tone: 'ok',
    icon: <IconHost />,
  },
  {
    id: 'sensor',
    label: 'Sensor',
    status: 'Online',
    tone: 'ok',
    icon: <IconSensor />,
  },
]

interface HomeNetworkDiagramProps {
  coreLabel: string
}

/**
 * Hex-ring device diagram — nodes stay inside the box (no column overlap).
 */
export function HomeNetworkDiagram({ coreLabel }: HomeNetworkDiagramProps) {
  const boxRef = useRef<HTMLDivElement | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)
  const nodeRefs = useRef<Array<HTMLDivElement | null>>([])

  useEffect(() => {
    const box = boxRef.current
    const svg = svgRef.current
    if (!box || !svg) return

    function layout() {
      const el = boxRef.current
      const linkSvg = svgRef.current
      if (!el || !linkSvg) return
      const rect = el.getBoundingClientRect()
      if (rect.width < 8) return

      const cx = rect.width / 2
      const cy = rect.height / 2
      const radius = rect.width * 0.32
      const half = 28

      nodeRefs.current.forEach((node, index) => {
        if (!node) return
        const rad = (ANGLES[index] * Math.PI) / 180
        const x = cx + radius * Math.cos(rad)
        const y = cy + radius * Math.sin(rad)
        node.style.left = `${x - half}px`
        node.style.top = `${y - half}px`
      })

      linkSvg.querySelectorAll('path.link').forEach((path) => path.remove())

      ANGLES.forEach((angle, index) => {
        const rad = (angle * Math.PI) / 180
        const nx = cx + radius * Math.cos(rad)
        const ny = cy + radius * Math.sin(rad)
        const bend = 14 * (index % 2 === 0 ? 1 : -1)
        const mx = (cx + nx) / 2 - Math.sin(rad) * bend
        const my = (cy + ny) / 2 + Math.cos(rad) * bend
        const path = document.createElementNS(
          'http://www.w3.org/2000/svg',
          'path',
        )
        path.setAttribute('d', `M ${cx} ${cy} Q ${mx} ${my} ${nx} ${ny}`)
        path.setAttribute('class', 'link home-diagram__link')
        path.style.animationDelay = `${index * 0.35}s`
        linkSvg.appendChild(path)
      })
    }

    layout()
    const observer = new ResizeObserver(() => layout())
    observer.observe(box)
    window.addEventListener('resize', layout)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', layout)
    }
  }, [])

  const [coreBurst, setCoreBurst] = useState(false)

  function triggerCoreBurst() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    setCoreBurst(false)
    // Restart CSS animation on each click.
    requestAnimationFrame(() => setCoreBurst(true))
  }

  return (
    <div className="home-diagram" aria-hidden="false">
      <div className="home-diagram__box" ref={boxRef}>
        <div className="home-diagram__ring home-diagram__ring--inner" />
        <div className="home-diagram__ring home-diagram__ring--outer" />
        <svg className="home-diagram__links" ref={svgRef} aria-hidden="true">
          <defs>
            <linearGradient id="homeDiagGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#3d6bf5" />
              <stop offset="100%" stopColor="#9db4ff" />
            </linearGradient>
          </defs>
        </svg>
        <button
          type="button"
          className={`home-diagram__core${coreBurst ? ' is-burst' : ''}`}
          aria-label={`${coreLabel} network hub`}
          onClick={triggerCoreBurst}
          onAnimationEnd={(event) => {
            if (event.animationName.includes('home-core-burst')) {
              setCoreBurst(false)
            }
          }}
        >
          <span className="home-diagram__core-ripple" aria-hidden="true" />
          <span className="home-diagram__core-label">{coreLabel}</span>
        </button>
        {NODES.map((node, index) => (
          <div
            key={node.id}
            className="home-diagram__node"
            ref={(el) => {
              nodeRefs.current[index] = el
            }}
          >
            <div className="home-diagram__bubble">{node.icon}</div>
            <div className="home-diagram__label">
              <span className="home-diagram__name">{node.label}</span>
              <span
                className={`home-diagram__status home-diagram__status--${node.tone}`}
              >
                {node.status}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
