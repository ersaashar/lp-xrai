import type { MessageKey } from '../../i18n';

export interface Detection {
  bbox: [number, number, number, number];
  class: string;
  confidence: number;
}

export type CaptureSource = 'capture' | 'baggage';

export interface Capture {
  id: number;
  source: CaptureSource;
  timestamp: string;
  image_path: string;
  detections: Detection[];
  type: string;
  sync_status?: 'pending' | 'synced' | 'failed';
  suspect_validity?: 'valid' | 'invalid' | null;
  duplicate_tag?: 'unique' | 'dups' | null;
  duplicate_status_raw?: string | null;
  duplicate_tag_updated_at?: string | null;
}

export interface TreeNode {
  name: string;
  rawName?: string;
  labelKey?: MessageKey;
  /** Ordered newest-first by the newest timestamp in the subtree. */
  children: TreeNode[];
  files: Capture[];
}
