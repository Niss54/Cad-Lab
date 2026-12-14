import type { ReactNode, SVGProps } from 'react'

// small stroke icons on a 24 px grid, drawn for this UI; they take the text color

type IconProps = Omit<SVGProps<SVGSVGElement>, 'children'> & { size?: number }

function Svg({ size = 18, children, ...props }: IconProps & { children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      {...props}
    >
      {children}
    </svg>
  )
}

// an isometric cube; `face` fills the face a view preset looks at
const TOP = '12,3 20,7.5 12,12 4,7.5'
const FRONT = '4,7.5 12,12 12,21 4,16.5'
const RIGHT = '12,12 20,7.5 20,16.5 12,21'
function Cube({ face, ...props }: IconProps & { face?: 'top' | 'front' | 'right' }) {
  const fill = { top: TOP, front: FRONT, right: RIGHT }
  return (
    <Svg {...props}>
      {face && <polygon points={fill[face]} fill="currentColor" fillOpacity={0.3} stroke="none" />}
      <polygon points={TOP} />
      <polyline points="4,7.5 4,16.5 12,21 20,16.5 20,7.5" />
      <line x1="12" y1="12" x2="12" y2="21" />
    </Svg>
  )
}

export const IconIso = (p: IconProps) => <Cube {...p} />
export const IconFront = (p: IconProps) => <Cube face="front" {...p} />
export const IconRight = (p: IconProps) => <Cube face="right" {...p} />
export const IconTop = (p: IconProps) => <Cube face="top" {...p} />

export const IconFit = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" />
    <rect x="9" y="9" width="6" height="6" rx="1" />
  </Svg>
)

export const IconDevice = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3" y="4" width="18" height="12" rx="1.5" />
    <path d="M9 20h6M12 16v4" />
  </Svg>
)

export const IconKeepout = (p: IconProps) => (
  <Svg {...p}>
    <rect x="4" y="6" width="16" height="12" rx="1.5" strokeDasharray="3 2.5" />
    <rect x="9" y="10" width="6" height="4" rx="1" />
  </Svg>
)

export const IconGrid = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 9h16M4 15h16M9 4v16M15 4v16" />
  </Svg>
)

export const IconPresent = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3" y="4" width="18" height="12" rx="1.5" />
    <path d="M12 16v4M8 20h8M10 8.5l4 1.5-4 1.5Z" />
  </Svg>
)

export const IconDownload = (p: IconProps) => (
  <Svg {...p}>
    <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />
  </Svg>
)

export const IconChevron = ({ open, ...p }: IconProps & { open: boolean }) => (
  <Svg size={16} {...p} style={{ transform: open ? 'rotate(90deg)' : undefined, transition: 'transform 120ms' }}>
    <path d="M9 6l6 6-6 6" />
  </Svg>
)

export const IconEye = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
    <circle cx="12" cy="12" r="2.75" />
  </Svg>
)

export const IconEyeOff = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 4l16 16M9.9 6A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.6 3.4M6.4 7.4A16 16 0 0 0 2.5 12S6 18.5 12 18.5a9 9 0 0 0 4.1-1" />
  </Svg>
)

export const IconPort = (p: IconProps) => (
  <Svg {...p}>
    <rect x="5" y="9" width="14" height="6" rx="3" />
    <path d="M9 12h6" />
  </Svg>
)

export const IconSheet = (p: IconProps) => (
  <Svg {...p}>
    <rect x="5" y="3.5" width="14" height="17" rx="1.5" />
    <path d="M8.5 8h7M8.5 12h7M8.5 16h4" />
  </Svg>
)

export const IconParam = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
    <circle cx="16" cy="7" r="2" />
    <circle cx="10" cy="17" r="2" />
  </Svg>
)

export const IconCheck = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="9" fill="currentColor" stroke="none" />
    <path d="M8 12.3l2.7 2.7L16 9.6" stroke="white" strokeWidth={2.2} />
  </Svg>
)

export const IconCross = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="9" fill="currentColor" stroke="none" />
    <path d="M9 9l6 6M15 9l-6 6" stroke="white" strokeWidth={2.2} />
  </Svg>
)

export const IconRuler = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 15.5 15.5 4 20 8.5 8.5 20Z" />
    <path d="M8 11.5l1.8 1.8M10.8 8.7l1.8 1.8M13.6 5.9l1.8 1.8" />
  </Svg>
)

export const IconDash = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="8.25" strokeDasharray="2.5 2.5" />
    <path d="M9 12h6" />
  </Svg>
)

// one icon per grammar op (grammar/schema.py)
const OP_ICONS: Record<string, ReactNode> = {
  box: (
    <>
      <polygon points={TOP} />
      <polyline points="4,7.5 4,16.5 12,21 20,16.5 20,7.5" />
      <line x1="12" y1="12" x2="12" y2="21" />
    </>
  ),
  cylinder: (
    <>
      <ellipse cx="12" cy="6.5" rx="7" ry="2.5" />
      <path d="M5 6.5v11c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-11" />
    </>
  ),
  polygon_extrude: (
    <>
      <path d="M5 9 12 4l7 5-2.5 4H7.5Z" />
      <path d="M5 9v6l2.5 4h9L19 15V9M7.5 13v6M16.5 13v6" />
    </>
  ),
  hole: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <circle cx="12" cy="12" r="4" />
    </>
  ),
  union: (
    <>
      <rect x="3.5" y="3.5" width="11" height="11" rx="1.5" />
      <rect x="9.5" y="9.5" width="11" height="11" rx="1.5" />
    </>
  ),
  cut: (
    <>
      <path d="M3.5 5A1.5 1.5 0 0 1 5 3.5h8A1.5 1.5 0 0 1 14.5 5v4.5H11a1.5 1.5 0 0 0-1.5 1.5v3.5H5A1.5 1.5 0 0 1 3.5 13Z" />
      <rect x="9.5" y="9.5" width="11" height="11" rx="1.5" strokeDasharray="2.5 2" />
    </>
  ),
  intersect: (
    <>
      <rect x="3.5" y="3.5" width="11" height="11" rx="1.5" strokeDasharray="2.5 2" />
      <rect x="9.5" y="9.5" width="11" height="11" rx="1.5" strokeDasharray="2.5 2" />
      <rect x="9.5" y="9.5" width="5" height="5" fill="currentColor" fillOpacity={0.4} />
    </>
  ),
  fillet: <path d="M4 20V10a6 6 0 0 1 6-6h10M4 20h16" />,
  chamfer: <path d="M4 20V10l6-6h10M4 20h16" />,
  shell: (
    <>
      <rect x="3.5" y="3.5" width="17" height="17" rx="1.5" />
      <rect x="7.5" y="7.5" width="9" height="9" rx="1" />
    </>
  ),
  translate: <path d="M12 3v18M3 12h18M12 3l-2.5 2.5M12 3l2.5 2.5M12 21l-2.5-2.5M12 21l2.5-2.5M3 12l2.5-2.5M3 12l2.5 2.5M21 12l-2.5-2.5M21 12l-2.5 2.5" />,
  rotate: (
    <>
      <path d="M19 12a7 7 0 1 1-2.05-4.95" />
      <path d="M19.5 4v4h-4" />
    </>
  ),
  mirror: (
    <>
      <path d="M12 3v18" strokeDasharray="2 2.5" />
      <path d="M9 6 3.5 17H9ZM15 6l5.5 11H15Z" />
    </>
  ),
  revolve: (
    <>
      <path d="M12 3v18" strokeDasharray="2 2.5" />
      <path d="M12 6h4l2 4-2 4v4h-4" />
      <path d="M12 6H8l-2 4 2 4v4h4" strokeOpacity={0.4} />
    </>
  ),
  loft: (
    <>
      <ellipse cx="12" cy="5.5" rx="3.5" ry="1.5" />
      <path d="M8.5 5.5 4.5 17.5M15.5 5.5l4 12" />
      <rect x="4.5" y="16" width="15" height="4" rx="1" />
    </>
  ),
  hole_pattern: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <circle cx="9" cy="9" r="1.5" />
      <circle cx="15" cy="9" r="1.5" />
      <circle cx="9" cy="15" r="1.5" />
      <circle cx="15" cy="15" r="1.5" />
    </>
  ),
}

export const OpIcon = ({ kind, ...p }: IconProps & { kind: string }) => (
  <Svg {...p}>{OP_ICONS[kind] ?? <circle cx="12" cy="12" r="7" />}</Svg>
)

export const IconLogo = (p: IconProps) => (
  <Svg {...p}>
    <polygon points="12,2.5 20.5,7.25 20.5,16.75 12,21.5 3.5,16.75 3.5,7.25" />
    <path d="M3.5 7.25 12 12l8.5-4.75M12 12v9.5" />
  </Svg>
)

// the same plain outline on every tile without a render; it never pretends to be the design
export const IconPartGlyph = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 15.5 12 20l8-4.5V9L12 4.5 4 9Z" />
    <path d="M4 9l8 4.5L20 9M12 13.5V20" />
    <path d="M8 11.3v4.5" strokeOpacity={0.5} />
  </Svg>
)

export const IconPlay = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 5.5v13l10-6.5Z" fill="currentColor" stroke="none" />
  </Svg>
)

export const IconActivity = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3 12h4l2.5-6 5 12 2.5-6h4" />
  </Svg>
)

export const IconPanel = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3.5" y="4.5" width="17" height="15" rx="1.5" />
    <path d="M14.5 4.5v15" />
  </Svg>
)

export const IconStability = (p: IconProps) => (
  <Svg {...p}>
    <path d="M12 4v14M5 20h14M8 18l4-14 4 14" />
  </Svg>
)

export const IconLayers = (p: IconProps) => (
  <Svg {...p}>
    <path d="m12 4 8.5 4.5L12 13 3.5 8.5Z" />
    <path d="m3.5 12.5 8.5 4.5 8.5-4.5M3.5 16.5 12 21l8.5-4.5" />
  </Svg>
)

export const IconPencil = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5Z" />
  </Svg>
)

export const IconSweep = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 12a8 8 0 0 1 13.7-5.6M20 12a8 8 0 0 1-13.7 5.6" />
    <path d="M18 3v4h-4M6 21v-4h4" />
  </Svg>
)

export const IconWrench = (p: IconProps) => (
  <Svg {...p}>
    <path d="M14.5 5.5a4 4 0 0 0 4.9 4.9L20 11l-9 9a2.1 2.1 0 0 1-3-3l9-9Z" />
  </Svg>
)

export const IconXCircle = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M9 9l6 6M15 9l-6 6" />
  </Svg>
)

export const IconPrev = (p: IconProps) => (
  <Svg {...p}>
    <path d="M15 6l-6 6 6 6" />
  </Svg>
)

export const IconNext = (p: IconProps) => (
  <Svg {...p}>
    <path d="M9 6l6 6-6 6" />
  </Svg>
)

export const IconImport = (p: IconProps) => (
  <Svg {...p}>
    <path d="M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5" />
    <path d="M4.5 15.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3" />
  </Svg>
)
