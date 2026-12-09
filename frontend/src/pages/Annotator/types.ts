export type Tool = 'select' | 'rectangle' | 'pen' | 'pan';

export interface Annotation {
  id: string;
  type: 'rectangle' | 'pen' | 'polygon';
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  fill: string;
  label?: string;
  normalized?: boolean; // If true, coordinates are 0-1
  points?: number[]; // For pen/polygon tools
}

export interface ImageFile {
  id: string;
  url: string;
  name: string;
  annotations: Annotation[];
  width?: number;
  height?: number;
}
