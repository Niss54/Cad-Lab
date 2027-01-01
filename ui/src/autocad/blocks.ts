// 12 real parametric architectural vector blocks (coordinates in local meters, centered around origin)

export type BlockShape =
  | { kind: 'rect'; x: number; y: number; w: number; h: number; fill?: string; stroke?: string }
  | { kind: 'circle'; cx: number; cy: number; r: number; fill?: string; stroke?: string }
  | { kind: 'line'; x1: number; y1: number; x2: number; y2: number; stroke?: string; dashed?: boolean }
  | { kind: 'arc'; cx: number; cy: number; r: number; startDeg: number; endDeg: number; stroke?: string }

export interface BlockDef {
  name: string
  category: string
  defaultLayer: string
  defaultColor: string
  w: number
  h: number
  shapes: BlockShape[]
}

export const BLOCK_LIBRARY: BlockDef[] = [
  {
    name: 'Door',
    category: 'Architectural',
    defaultLayer: 'doors',
    defaultColor: '#4ade80',
    w: 0.9,
    h: 0.9,
    shapes: [
      { kind: 'line', x1: -0.45, y1: -0.45, x2: -0.45, y2: 0.45 },
      { kind: 'arc', cx: -0.45, cy: -0.45, r: 0.9, startDeg: 0, endDeg: 90 },
      { kind: 'line', x1: -0.45, y1: -0.45, x2: 0.45, y2: -0.45, dashed: true },
    ],
  },
  {
    name: 'Window',
    category: 'Architectural',
    defaultLayer: 'windows',
    defaultColor: '#38bdf8',
    w: 1.5,
    h: 0.2,
    shapes: [
      { kind: 'rect', x: -0.75, y: -0.1, w: 1.5, h: 0.2 },
      { kind: 'line', x1: -0.75, y1: -0.02, x2: 0.75, y2: -0.02 },
      { kind: 'line', x1: -0.75, y1: 0.02, x2: 0.75, y2: 0.02 },
      { kind: 'line', x1: 0, y1: -0.1, x2: 0, y2: 0.1 },
    ],
  },
  {
    name: 'Bed',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#818cf8',
    w: 1.8,
    h: 2.0,
    shapes: [
      { kind: 'rect', x: -0.9, y: -1.0, w: 1.8, h: 2.0, fill: 'rgba(96,165,250,0.08)' },
      { kind: 'rect', x: -0.78, y: 0.45, w: 0.68, h: 0.42 },
      { kind: 'rect', x: 0.1, y: 0.45, w: 0.68, h: 0.42 },
      { kind: 'line', x1: -0.9, y1: 0.2, x2: 0.9, y2: 0.2 },
      { kind: 'line', x1: -0.9, y1: -0.4, x2: 0.9, y2: 0.2 },
    ],
  },
  {
    name: 'Sofa',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#60a5fa',
    w: 2.2,
    h: 0.9,
    shapes: [
      { kind: 'rect', x: -1.1, y: -0.45, w: 2.2, h: 0.9, fill: 'rgba(96,165,250,0.08)' },
      { kind: 'rect', x: -1.1, y: 0.22, w: 2.2, h: 0.23 },
      { kind: 'rect', x: -1.1, y: -0.45, w: 0.22, h: 0.67 },
      { kind: 'rect', x: 0.88, y: -0.45, w: 0.22, h: 0.67 },
      { kind: 'line', x1: -0.29, y1: -0.45, x2: -0.29, y2: 0.22 },
      { kind: 'line', x1: 0.29, y1: -0.45, x2: 0.29, y2: 0.22 },
    ],
  },
  {
    name: 'Table',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#f59e0b',
    w: 1.6,
    h: 1.0,
    shapes: [
      { kind: 'rect', x: -0.8, y: -0.5, w: 1.6, h: 1.0, fill: 'rgba(245,158,11,0.08)' },
      { kind: 'rect', x: -0.62, y: 0.55, w: 0.42, h: 0.34 },
      { kind: 'rect', x: 0.2, y: 0.55, w: 0.42, h: 0.34 },
      { kind: 'rect', x: -0.62, y: -0.89, w: 0.42, h: 0.34 },
      { kind: 'rect', x: 0.2, y: -0.89, w: 0.42, h: 0.34 },
    ],
  },
  {
    name: 'Chair',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#f59e0b',
    w: 0.5,
    h: 0.5,
    shapes: [
      { kind: 'rect', x: -0.25, y: -0.25, w: 0.5, h: 0.5 },
      { kind: 'rect', x: -0.25, y: 0.14, w: 0.5, h: 0.11 },
    ],
  },
  {
    name: 'Plant',
    category: 'Decor',
    defaultLayer: 'doors',
    defaultColor: '#4ade80',
    w: 0.6,
    h: 0.6,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.28, fill: 'rgba(74,222,128,0.12)' },
      { kind: 'circle', cx: 0, cy: 0, r: 0.1 },
      { kind: 'line', x1: -0.22, y1: -0.22, x2: 0.22, y2: 0.22 },
      { kind: 'line', x1: -0.22, y1: 0.22, x2: 0.22, y2: -0.22 },
      { kind: 'line', x1: 0, y1: -0.28, x2: 0, y2: 0.28 },
      { kind: 'line', x1: -0.28, y1: 0, x2: 0.28, y2: 0 },
    ],
  },
  {
    name: 'Toilet',
    category: 'Plumbing',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 0.45,
    h: 0.72,
    shapes: [
      { kind: 'rect', x: -0.22, y: 0.14, w: 0.44, h: 0.22 },
      { kind: 'circle', cx: 0, cy: -0.08, r: 0.2 },
    ],
  },
  {
    name: 'Sink',
    category: 'Plumbing',
    defaultLayer: 'furniture',
    defaultColor: '#4ade80',
    w: 0.9,
    h: 0.5,
    shapes: [
      { kind: 'rect', x: -0.45, y: -0.25, w: 0.9, h: 0.5 },
      { kind: 'rect', x: -0.37, y: -0.17, w: 0.34, h: 0.34 },
      { kind: 'rect', x: 0.03, y: -0.17, w: 0.34, h: 0.34 },
      { kind: 'circle', cx: -0.2, cy: 0, r: 0.04 },
      { kind: 'circle', cx: 0.2, cy: 0, r: 0.04 },
    ],
  },
  {
    name: 'Stove',
    category: 'Kitchen',
    defaultLayer: 'furniture',
    defaultColor: '#4ade80',
    w: 0.75,
    h: 0.55,
    shapes: [
      { kind: 'rect', x: -0.375, y: -0.275, w: 0.75, h: 0.55 },
      { kind: 'circle', cx: -0.18, cy: -0.12, r: 0.09 },
      { kind: 'circle', cx: 0.18, cy: -0.12, r: 0.09 },
      { kind: 'circle', cx: -0.18, cy: 0.12, r: 0.09 },
      { kind: 'circle', cx: 0.18, cy: 0.12, r: 0.09 },
    ],
  },
  {
    name: 'Fridge',
    category: 'Kitchen',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 0.75,
    h: 0.7,
    shapes: [
      { kind: 'rect', x: -0.375, y: -0.35, w: 0.75, h: 0.7, fill: 'rgba(148,163,184,0.08)' },
      { kind: 'line', x1: -0.375, y1: -0.35, x2: 0.375, y2: 0.35 },
      { kind: 'line', x1: -0.375, y1: 0.35, x2: 0.375, y2: -0.35 },
    ],
  },
  {
    name: 'Car',
    category: 'Site',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 1.85,
    h: 4.2,
    shapes: [
      { kind: 'rect', x: -0.925, y: -2.1, w: 1.85, h: 4.2, fill: 'rgba(148,163,184,0.06)' },
      { kind: 'rect', x: -0.78, y: -1.1, w: 1.56, h: 2.1 },
      { kind: 'line', x1: -0.925, y1: 1.3, x2: 0.925, y2: 1.3 },
      { kind: 'line', x1: -0.925, y1: -1.5, x2: 0.925, y2: -1.5 },
    ],
  },
  {
    name: 'Tree',
    category: 'Site',
    defaultLayer: 'dimensions',
    defaultColor: '#4ade80',
    w: 1.2,
    h: 1.2,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.55, fill: 'rgba(74,222,128,0.08)' },
      { kind: 'circle', cx: 0, cy: 0, r: 0.14 },
      { kind: 'line', x1: -0.45, y1: 0, x2: 0.45, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.45, x2: 0, y2: 0.45 },
      { kind: 'line', x1: -0.32, y1: -0.32, x2: 0.32, y2: 0.32 },
      { kind: 'line', x1: -0.32, y1: 0.32, x2: 0.32, y2: -0.32 },
    ],
  },
  {
    name: 'Light',
    category: 'Electrical',
    defaultLayer: 'windows',
    defaultColor: '#fde047',
    w: 0.55,
    h: 0.55,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0.06, r: 0.2 },
      { kind: 'line', x1: -0.09, y1: -0.22, x2: 0.09, y2: -0.22 },
      { kind: 'line', x1: -0.07, y1: -0.14, x2: 0.07, y2: -0.14 },
      { kind: 'line', x1: 0, y1: 0.29, x2: 0, y2: 0.38 },
      { kind: 'line', x1: -0.24, y1: 0.22, x2: -0.32, y2: 0.28 },
      { kind: 'line', x1: 0.24, y1: 0.22, x2: 0.32, y2: 0.28 },
    ],
  },
  {
    name: 'Stairs',
    category: 'Architectural',
    defaultLayer: 'walls',
    defaultColor: '#cbd5e1',
    w: 1.2,
    h: 3.0,
    shapes: [
      { kind: 'rect', x: -0.6, y: -1.5, w: 1.2, h: 3.0 },
      { kind: 'line', x1: -0.6, y1: -1.0, x2: 0.6, y2: -1.0 },
      { kind: 'line', x1: -0.6, y1: -0.5, x2: 0.6, y2: -0.5 },
      { kind: 'line', x1: -0.6, y1: 0.0, x2: 0.6, y2: 0.0 },
      { kind: 'line', x1: -0.6, y1: 0.5, x2: 0.6, y2: 0.5 },
      { kind: 'line', x1: -0.6, y1: 1.0, x2: 0.6, y2: 1.0 },
      { kind: 'line', x1: 0, y1: -1.3, x2: 0, y2: 1.3 },
      { kind: 'line', x1: -0.22, y1: 1.02, x2: 0, y2: 1.3 },
      { kind: 'line', x1: 0.22, y1: 1.02, x2: 0, y2: 1.3 },
    ],
  },
  {
    name: 'NorthArrow',
    category: 'Symbols',
    defaultLayer: 'dimensions',
    defaultColor: '#e2e8f0',
    w: 1.2,
    h: 1.2,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.52 },
      { kind: 'line', x1: 0, y1: -0.58, x2: 0, y2: 0.6 },
      { kind: 'line', x1: -0.58, y1: 0, x2: 0.58, y2: 0 },
      { kind: 'line', x1: -0.22, y1: 0.15, x2: 0, y2: 0.56 },
      { kind: 'line', x1: 0.22, y1: 0.15, x2: 0, y2: 0.56 },
    ],
  },
  {
    name: 'Level',
    category: 'Symbols',
    defaultLayer: 'dimensions',
    defaultColor: '#93c5fd',
    w: 1.0,
    h: 1.0,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.36 },
      { kind: 'line', x1: -0.5, y1: 0, x2: 0.5, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.5, x2: 0, y2: 0.5 },
      { kind: 'line', x1: -0.36, y1: 0, x2: 0, y2: 0.36 },
      { kind: 'line', x1: 0, y1: -0.36, x2: 0.36, y2: 0 },
    ],
  },
  {
    name: 'Section',
    category: 'Symbols',
    defaultLayer: 'dimensions',
    defaultColor: '#f8fafc',
    w: 1.1,
    h: 1.1,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.38 },
      { kind: 'line', x1: -0.55, y1: 0, x2: 0.55, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.55, x2: 0, y2: 0.55 },
      { kind: 'line', x1: -0.38, y1: 0.38, x2: 0, y2: 0.55 },
      { kind: 'line', x1: 0.38, y1: 0.38, x2: 0, y2: 0.55 },
    ],
  },
  {
    name: 'Detail',
    category: 'Symbols',
    defaultLayer: 'dimensions',
    defaultColor: '#fde047',
    w: 1.1,
    h: 1.1,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.44 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.24 },
      { kind: 'line', x1: -0.52, y1: 0, x2: 0.52, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.52, x2: 0, y2: 0.52 },
    ],
  },
  // --- Architectural / Residential Extensions ---
  {
    name: 'DoubleDoor',
    category: 'Architectural',
    defaultLayer: 'doors',
    defaultColor: '#4ade80',
    w: 1.5,
    h: 0.85,
    shapes: [
      { kind: 'line', x1: -0.75, y1: -0.4, x2: -0.75, y2: 0.35 },
      { kind: 'arc', cx: -0.75, cy: -0.4, r: 0.75, startDeg: 0, endDeg: 90 },
      { kind: 'line', x1: 0.75, y1: -0.4, x2: 0.75, y2: 0.35 },
      { kind: 'arc', cx: 0.75, cy: -0.4, r: 0.75, startDeg: 90, endDeg: 180 },
      { kind: 'line', x1: -0.75, y1: -0.4, x2: 0.75, y2: -0.4, dashed: true },
    ],
  },
  {
    name: 'SlidingDoor',
    category: 'Architectural',
    defaultLayer: 'doors',
    defaultColor: '#38bdf8',
    w: 1.8,
    h: 0.24,
    shapes: [
      { kind: 'rect', x: -0.9, y: -0.12, w: 1.8, h: 0.24 },
      { kind: 'rect', x: -0.88, y: -0.02, w: 0.94, h: 0.1 },
      { kind: 'rect', x: -0.06, y: -0.08, w: 0.94, h: 0.1 },
    ],
  },
  {
    name: 'Ventilator',
    category: 'Architectural',
    defaultLayer: 'windows',
    defaultColor: '#7dd3fc',
    w: 0.75,
    h: 0.2,
    shapes: [
      { kind: 'rect', x: -0.375, y: -0.1, w: 0.75, h: 0.2 },
      { kind: 'line', x1: -0.375, y1: -0.1, x2: 0.375, y2: 0.1 },
      { kind: 'line', x1: -0.375, y1: 0.1, x2: 0.375, y2: -0.1 },
    ],
  },
  {
    name: 'Column',
    category: 'Architectural',
    defaultLayer: 'columns',
    defaultColor: '#ef4444',
    w: 0.3,
    h: 0.3,
    shapes: [
      { kind: 'rect', x: -0.15, y: -0.15, w: 0.3, h: 0.3, fill: 'rgba(239,68,68,0.35)' },
      { kind: 'line', x1: -0.15, y1: -0.15, x2: 0.15, y2: 0.15 },
      { kind: 'line', x1: -0.15, y1: 0.15, x2: 0.15, y2: -0.15 },
    ],
  },
  {
    name: 'Wardrobe',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#a78bfa',
    w: 1.8,
    h: 0.6,
    shapes: [
      { kind: 'rect', x: -0.9, y: -0.3, w: 1.8, h: 0.6, fill: 'rgba(167,139,250,0.08)' },
      { kind: 'line', x1: -0.9, y1: -0.3, x2: 0.9, y2: 0.3 },
      { kind: 'line', x1: -0.9, y1: 0.3, x2: 0.9, y2: -0.3 },
    ],
  },
  {
    name: 'SingleBed',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#818cf8',
    w: 1.0,
    h: 1.9,
    shapes: [
      { kind: 'rect', x: -0.5, y: -0.95, w: 1.0, h: 1.9, fill: 'rgba(129,140,248,0.08)' },
      { kind: 'rect', x: -0.38, y: 0.48, w: 0.76, h: 0.36 },
      { kind: 'line', x1: -0.5, y1: 0.25, x2: 0.5, y2: 0.25 },
    ],
  },
  {
    name: 'L_Sofa',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#60a5fa',
    w: 2.4,
    h: 1.6,
    shapes: [
      { kind: 'rect', x: -1.2, y: 0.0, w: 2.4, h: 0.8, fill: 'rgba(96,165,250,0.08)' },
      { kind: 'rect', x: -1.2, y: -0.8, w: 0.8, h: 0.8, fill: 'rgba(96,165,250,0.08)' },
      { kind: 'rect', x: -1.2, y: 0.62, w: 2.4, h: 0.18 },
      { kind: 'line', x1: -0.4, y1: 0, x2: -0.4, y2: 0.62 },
      { kind: 'line', x1: 0.4, y1: 0, x2: 0.4, y2: 0.62 },
    ],
  },
  {
    name: 'CoffeeTable',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#f59e0b',
    w: 1.1,
    h: 0.6,
    shapes: [
      { kind: 'rect', x: -0.55, y: -0.3, w: 1.1, h: 0.6, fill: 'rgba(245,158,11,0.08)' },
      { kind: 'rect', x: -0.45, y: -0.2, w: 0.9, h: 0.4 },
    ],
  },
  {
    name: 'TVUnit',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 1.6,
    h: 0.4,
    shapes: [
      { kind: 'rect', x: -0.8, y: -0.2, w: 1.6, h: 0.4 },
      { kind: 'rect', x: -0.6, y: 0.04, w: 1.2, h: 0.08 },
    ],
  },
  {
    name: 'StudyDesk',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#fbbf24',
    w: 1.2,
    h: 0.65,
    shapes: [
      { kind: 'rect', x: -0.6, y: -0.325, w: 1.2, h: 0.65 },
      { kind: 'rect', x: -0.25, y: 0.02, w: 0.5, h: 0.22 },
      { kind: 'circle', cx: 0, cy: -0.46, r: 0.16 },
    ],
  },
  {
    name: 'Dining6',
    category: 'Furniture',
    defaultLayer: 'furniture',
    defaultColor: '#f59e0b',
    w: 2.0,
    h: 1.5,
    shapes: [
      { kind: 'rect', x: -0.9, y: -0.45, w: 1.8, h: 0.9, fill: 'rgba(245,158,11,0.08)' },
      { kind: 'rect', x: -0.75, y: 0.5, w: 0.36, h: 0.24 },
      { kind: 'rect', x: -0.18, y: 0.5, w: 0.36, h: 0.24 },
      { kind: 'rect', x: 0.39, y: 0.5, w: 0.36, h: 0.24 },
      { kind: 'rect', x: -0.75, y: -0.74, w: 0.36, h: 0.24 },
      { kind: 'rect', x: -0.18, y: -0.74, w: 0.36, h: 0.24 },
      { kind: 'rect', x: 0.39, y: -0.74, w: 0.36, h: 0.24 },
    ],
  },
  // --- Kitchen & Utility ---
  {
    name: 'Chimney',
    category: 'Kitchen',
    defaultLayer: 'furniture',
    defaultColor: '#cbd5e1',
    w: 0.75,
    h: 0.5,
    shapes: [
      { kind: 'rect', x: -0.375, y: -0.25, w: 0.75, h: 0.5 },
      { kind: 'line', x1: -0.375, y1: -0.25, x2: 0.375, y2: 0.25, dashed: true },
      { kind: 'line', x1: -0.375, y1: 0.25, x2: 0.375, y2: -0.25, dashed: true },
    ],
  },
  {
    name: 'WashMachine',
    category: 'Kitchen',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 0.65,
    h: 0.65,
    shapes: [
      { kind: 'rect', x: -0.325, y: -0.325, w: 0.65, h: 0.65 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.22 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.12 },
    ],
  },
  {
    name: 'KitchenCounter',
    category: 'Kitchen',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 2.4,
    h: 0.62,
    shapes: [
      { kind: 'rect', x: -1.2, y: -0.31, w: 2.4, h: 0.62, fill: 'rgba(148,163,184,0.08)' },
      { kind: 'line', x1: -1.2, y1: -0.25, x2: 1.2, y2: -0.25 },
    ],
  },
  // --- Plumbing & Sanitary (IS/NBC) ---
  {
    name: 'WashBasin',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 0.55,
    h: 0.45,
    shapes: [
      { kind: 'rect', x: -0.275, y: -0.225, w: 0.55, h: 0.45 },
      { kind: 'circle', cx: 0, cy: -0.02, r: 0.16 },
      { kind: 'circle', cx: 0, cy: -0.02, r: 0.03 },
    ],
  },
  {
    name: 'Shower',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 0.9,
    h: 0.9,
    shapes: [
      { kind: 'rect', x: -0.45, y: -0.45, w: 0.9, h: 0.9 },
      { kind: 'line', x1: -0.45, y1: -0.45, x2: 0.45, y2: 0.45 },
      { kind: 'line', x1: -0.45, y1: 0.45, x2: 0.45, y2: -0.45 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.07 },
    ],
  },
  {
    name: 'Bathtub',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 1.7,
    h: 0.78,
    shapes: [
      { kind: 'rect', x: -0.85, y: -0.39, w: 1.7, h: 0.78 },
      { kind: 'rect', x: -0.74, y: -0.28, w: 1.48, h: 0.56 },
      { kind: 'circle', cx: -0.58, cy: 0, r: 0.04 },
    ],
  },
  {
    name: 'FloorTrap',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#06b6d4',
    w: 0.3,
    h: 0.3,
    shapes: [
      { kind: 'rect', x: -0.15, y: -0.15, w: 0.3, h: 0.3 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.09 },
      { kind: 'line', x1: -0.15, y1: -0.15, x2: 0.15, y2: 0.15 },
      { kind: 'line', x1: -0.15, y1: 0.15, x2: 0.15, y2: -0.15 },
    ],
  },
  {
    name: 'Manhole',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#0ea5e9',
    w: 0.6,
    h: 0.6,
    shapes: [
      { kind: 'rect', x: -0.3, y: -0.3, w: 0.6, h: 0.6 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.22 },
      { kind: 'line', x1: -0.22, y1: 0, x2: 0.22, y2: 0 },
    ],
  },
  {
    name: 'OverheadTank',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#0284c7',
    w: 1.2,
    h: 1.2,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.56, fill: 'rgba(2,132,199,0.12)' },
      { kind: 'circle', cx: 0, cy: 0, r: 0.42 },
      { kind: 'line', x1: -0.4, y1: 0, x2: 0.4, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.4, x2: 0, y2: 0.4 },
    ],
  },
  {
    name: 'Geyser',
    category: 'Plumbing',
    defaultLayer: 'plumbing',
    defaultColor: '#f97316',
    w: 0.45,
    h: 0.45,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.2 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.1 },
    ],
  },
  // --- Electrical (IS / NBC Standard Symbols) ---
  {
    name: 'CeilingFan',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#fde047',
    w: 0.9,
    h: 0.9,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.11 },
      { kind: 'line', x1: 0, y1: 0.11, x2: 0, y2: 0.44 },
      { kind: 'line', x1: 0.09, y1: -0.06, x2: 0.38, y2: -0.22 },
      { kind: 'line', x1: -0.09, y1: -0.06, x2: -0.38, y2: -0.22 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.44 },
    ],
  },
  {
    name: 'TubeLight',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#fef08a',
    w: 1.1,
    h: 0.22,
    shapes: [
      { kind: 'rect', x: -0.55, y: -0.06, w: 1.1, h: 0.12 },
      { kind: 'line', x1: -0.55, y1: -0.11, x2: -0.55, y2: 0.11 },
      { kind: 'line', x1: 0.55, y1: -0.11, x2: 0.55, y2: 0.11 },
    ],
  },
  {
    name: 'WallLight',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#fde047',
    w: 0.4,
    h: 0.35,
    shapes: [
      { kind: 'arc', cx: 0, cy: -0.1, r: 0.18, startDeg: 0, endDeg: 180 },
      { kind: 'line', x1: -0.18, y1: -0.1, x2: 0.18, y2: -0.1 },
      { kind: 'line', x1: 0, y1: 0.08, x2: 0, y2: 0.18 },
    ],
  },
  {
    name: 'SwitchBoard',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#facc15',
    w: 0.36,
    h: 0.24,
    shapes: [
      { kind: 'rect', x: -0.18, y: -0.12, w: 0.36, h: 0.24 },
      { kind: 'circle', cx: -0.08, cy: 0, r: 0.03 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.03 },
      { kind: 'circle', cx: 0.08, cy: 0, r: 0.03 },
    ],
  },
  {
    name: 'Socket5A',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#facc15',
    w: 0.32,
    h: 0.32,
    shapes: [
      { kind: 'arc', cx: 0, cy: -0.06, r: 0.14, startDeg: 0, endDeg: 180 },
      { kind: 'line', x1: -0.14, y1: -0.06, x2: 0.14, y2: -0.06 },
      { kind: 'line', x1: 0, y1: 0.08, x2: 0, y2: 0.16 },
    ],
  },
  {
    name: 'Socket15A',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#f97316',
    w: 0.36,
    h: 0.36,
    shapes: [
      { kind: 'arc', cx: 0, cy: -0.06, r: 0.15, startDeg: 0, endDeg: 180 },
      { kind: 'line', x1: -0.15, y1: -0.06, x2: 0.15, y2: -0.06 },
      { kind: 'line', x1: -0.06, y1: 0.08, x2: -0.06, y2: 0.17 },
      { kind: 'line', x1: 0.06, y1: 0.08, x2: 0.06, y2: 0.17 },
    ],
  },
  {
    name: 'DBPanel',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#fb923c',
    w: 0.55,
    h: 0.32,
    shapes: [
      { kind: 'rect', x: -0.275, y: -0.16, w: 0.55, h: 0.32 },
      { kind: 'line', x1: -0.275, y1: -0.16, x2: 0.275, y2: 0.16 },
      { kind: 'line', x1: -0.275, y1: 0.16, x2: 0.275, y2: -0.16 },
    ],
  },
  {
    name: 'ACPoint',
    category: 'Electrical',
    defaultLayer: 'electrical',
    defaultColor: '#38bdf8',
    w: 0.4,
    h: 0.4,
    shapes: [
      { kind: 'rect', x: -0.2, y: -0.2, w: 0.4, h: 0.4 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.12 },
    ],
  },
  {
    name: 'ExhaustFan',
    category: 'HVAC',
    defaultLayer: 'hvac',
    defaultColor: '#2dd4bf',
    w: 0.45,
    h: 0.45,
    shapes: [
      { kind: 'rect', x: -0.225, y: -0.225, w: 0.45, h: 0.45 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.17 },
      { kind: 'line', x1: -0.12, y1: -0.12, x2: 0.12, y2: 0.12 },
      { kind: 'line', x1: -0.12, y1: 0.12, x2: 0.12, y2: -0.12 },
    ],
  },
  {
    name: 'ACIndoor',
    category: 'HVAC',
    defaultLayer: 'hvac',
    defaultColor: '#22d3ee',
    w: 1.0,
    h: 0.32,
    shapes: [
      { kind: 'rect', x: -0.5, y: -0.16, w: 1.0, h: 0.32, fill: 'rgba(34,211,238,0.1)' },
      { kind: 'line', x1: -0.44, y1: -0.06, x2: 0.44, y2: -0.06 },
      { kind: 'line', x1: -0.44, y1: 0.04, x2: 0.44, y2: 0.04 },
    ],
  },
  {
    name: 'DuctGrille',
    category: 'HVAC',
    defaultLayer: 'hvac',
    defaultColor: '#5eead4',
    w: 0.7,
    h: 0.45,
    shapes: [
      { kind: 'rect', x: -0.35, y: -0.225, w: 0.7, h: 0.45 },
      { kind: 'line', x1: -0.35, y1: -0.08, x2: 0.35, y2: -0.08 },
      { kind: 'line', x1: -0.35, y1: 0.08, x2: 0.35, y2: 0.08 },
    ],
  },
  // --- Mechanical Fasteners & Process ---
  {
    name: 'BoltM10',
    category: 'Mechanical',
    defaultLayer: '0',
    defaultColor: '#cbd5e1',
    w: 0.4,
    h: 0.4,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.17 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.09 },
      { kind: 'line', x1: -0.2, y1: 0, x2: 0.2, y2: 0 },
      { kind: 'line', x1: 0, y1: -0.2, x2: 0, y2: 0.2 },
    ],
  },
  {
    name: 'HexNut',
    category: 'Mechanical',
    defaultLayer: '0',
    defaultColor: '#e2e8f0',
    w: 0.44,
    h: 0.44,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.19 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.1 },
    ],
  },
  {
    name: 'Bearing',
    category: 'Mechanical',
    defaultLayer: '0',
    defaultColor: '#93c5fd',
    w: 0.7,
    h: 0.7,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.32 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.16 },
      { kind: 'circle', cx: 0.24, cy: 0, r: 0.04 },
      { kind: 'circle', cx: -0.24, cy: 0, r: 0.04 },
      { kind: 'circle', cx: 0, cy: 0.24, r: 0.04 },
      { kind: 'circle', cx: 0, cy: -0.24, r: 0.04 },
    ],
  },
  {
    name: 'Valve',
    category: 'Mechanical',
    defaultLayer: 'plumbing',
    defaultColor: '#f59e0b',
    w: 0.6,
    h: 0.42,
    shapes: [
      { kind: 'line', x1: -0.28, y1: -0.18, x2: -0.28, y2: 0.18 },
      { kind: 'line', x1: -0.28, y1: -0.18, x2: 0.28, y2: 0.18 },
      { kind: 'line', x1: 0.28, y1: -0.18, x2: 0.28, y2: 0.18 },
      { kind: 'line', x1: 0.28, y1: -0.18, x2: -0.28, y2: 0.18 },
    ],
  },
  {
    name: 'Pump',
    category: 'Mechanical',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 0.65,
    h: 0.65,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.28 },
      { kind: 'line', x1: -0.12, y1: -0.22, x2: 0.24, y2: 0 },
      { kind: 'line', x1: 0.24, y1: 0, x2: -0.12, y2: 0.22 },
      { kind: 'line', x1: -0.12, y1: 0.22, x2: -0.12, y2: -0.22 },
    ],
  },
  // --- Civil / Site / Landscape ---
  {
    name: 'Bike',
    category: 'Site',
    defaultLayer: 'furniture',
    defaultColor: '#94a3b8',
    w: 0.75,
    h: 2.0,
    shapes: [
      { kind: 'rect', x: -0.22, y: -0.85, w: 0.44, h: 1.7 },
      { kind: 'line', x1: -0.36, y1: 0.45, x2: 0.36, y2: 0.45 },
      { kind: 'circle', cx: 0, cy: -0.78, r: 0.16 },
      { kind: 'circle', cx: 0, cy: 0.78, r: 0.16 },
    ],
  },
  {
    name: 'Gate',
    category: 'Site',
    defaultLayer: 'walls',
    defaultColor: '#f59e0b',
    w: 3.0,
    h: 0.32,
    shapes: [
      { kind: 'rect', x: -1.5, y: -0.12, w: 3.0, h: 0.24 },
      { kind: 'rect', x: -1.5, y: -0.16, w: 0.24, h: 0.32 },
      { kind: 'rect', x: 1.26, y: -0.16, w: 0.24, h: 0.32 },
      { kind: 'line', x1: -1.26, y1: 0, x2: 1.26, y2: 0, dashed: true },
    ],
  },
  {
    name: 'SepticTank',
    category: 'Site',
    defaultLayer: 'plumbing',
    defaultColor: '#0ea5e9',
    w: 2.4,
    h: 1.2,
    shapes: [
      { kind: 'rect', x: -1.2, y: -0.6, w: 2.4, h: 1.2 },
      { kind: 'line', x1: 0.3, y1: -0.6, x2: 0.3, y2: 0.6 },
      { kind: 'circle', cx: -0.45, cy: 0, r: 0.18 },
      { kind: 'circle', cx: 0.75, cy: 0, r: 0.16 },
    ],
  },
  {
    name: 'Borewell',
    category: 'Site',
    defaultLayer: 'plumbing',
    defaultColor: '#38bdf8',
    w: 0.8,
    h: 0.8,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.35 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.18 },
      { kind: 'circle', cx: 0, cy: 0, r: 0.06 },
    ],
  },
  // --- Annotation Tags ---
  {
    name: 'GridBubble',
    category: 'Symbols',
    defaultLayer: 'centerline',
    defaultColor: '#e879f9',
    w: 0.9,
    h: 0.9,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.38 },
      { kind: 'line', x1: -0.44, y1: 0, x2: 0.44, y2: 0 },
    ],
  },
  {
    name: 'DoorTag',
    category: 'Symbols',
    defaultLayer: 'dimensions',
    defaultColor: '#4ade80',
    w: 0.7,
    h: 0.42,
    shapes: [
      { kind: 'rect', x: -0.34, y: -0.18, w: 0.68, h: 0.36 },
      { kind: 'line', x1: -0.34, y1: 0, x2: 0.34, y2: 0 },
    ],
  },
  {
    name: 'WindowTag',
    category: 'Symbols',
    defaultLayer: 'windows',
    defaultColor: '#38bdf8',
    w: 0.72,
    h: 0.56,
    shapes: [
      { kind: 'circle', cx: 0, cy: 0, r: 0.28 },
      { kind: 'line', x1: -0.28, y1: 0, x2: 0.28, y2: 0 },
    ],
  },
]

export function listBlockCategories(): string[] {
  return [...new Set(BLOCK_LIBRARY.map((b) => b.category))]
}

export function listBlocksByCategory(category: string): BlockDef[] {
  const lower = category.toLowerCase()
  return BLOCK_LIBRARY.filter((b) => b.category.toLowerCase() === lower)
}

export const PRIMARY_BLOCK_NAMES = ['Door', 'Window', 'Chair', 'Table', 'Bed', 'Sofa', 'Tree', 'Car', 'Light']

import type { CustomBlockRecord } from './types'

export function normalizeCustomBlock(rec: CustomBlockRecord): BlockDef {
  const shapes: BlockShape[] = []
  for (const s of rec.shapes) {
    if (s.kind === 'rect') {
      shapes.push({ kind: 'rect', x: s.x ?? 0, y: s.y ?? 0, w: s.w ?? 0, h: s.h ?? 0, fill: s.fill, stroke: s.stroke })
    } else if (s.kind === 'circle') {
      shapes.push({ kind: 'circle', cx: s.cx ?? 0, cy: s.cy ?? 0, r: s.r ?? 0.5, fill: s.fill, stroke: s.stroke })
    } else if (s.kind === 'line') {
      shapes.push({ kind: 'line', x1: s.x1 ?? 0, y1: s.y1 ?? 0, x2: s.x2 ?? 0, y2: s.y2 ?? 0, stroke: s.stroke, dashed: s.dashed })
    } else if (s.kind === 'arc') {
      shapes.push({ kind: 'arc', cx: s.cx ?? 0, cy: s.cy ?? 0, r: s.r ?? 0.5, startDeg: s.startDeg ?? 0, endDeg: s.endDeg ?? 90, stroke: s.stroke })
    }
  }
  return { name: rec.name, category: rec.category, defaultLayer: rec.defaultLayer, defaultColor: rec.defaultColor, w: rec.w, h: rec.h, shapes }
}

export function getBlockDef(name?: string, customBlocks?: Record<string, CustomBlockRecord>): BlockDef | undefined {
  if (!name) return undefined
  if (customBlocks?.[name]) return normalizeCustomBlock(customBlocks[name])
  const lower = name.toLowerCase()
  const builtIn = BLOCK_LIBRARY.find((b) => b.name.toLowerCase() === lower)
  if (builtIn) return builtIn
  if (customBlocks) {
    for (const [k, v] of Object.entries(customBlocks)) {
      if (k.toLowerCase() === lower) return normalizeCustomBlock(v)
    }
  }
  return undefined
}

export function blockArcPath(cx: number, cy: number, r: number, startDeg: number, endDeg: number): string {
  const s = (startDeg * Math.PI) / 180
  const e = (endDeg * Math.PI) / 180
  const x1 = cx + r * Math.cos(s)
  const y1 = cy + r * Math.sin(s)
  const x2 = cx + r * Math.cos(e)
  const y2 = cy + r * Math.sin(e)
  const large = Math.abs(endDeg - startDeg) > 180 ? 1 : 0
  return `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}`
}
