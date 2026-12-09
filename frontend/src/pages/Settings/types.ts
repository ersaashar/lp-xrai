export interface ModelMetadata {
  model_name: string | null;
  description: string | null;
  date: string | null;
}

export interface ModelOption extends ModelMetadata {
  path: string;
  folder_name: string;
}
export interface BaggageConfig {
  enabled: boolean;
  show_boxes: boolean;
  confidence_threshold: number;
  model_path?: string;
  trim_image?: boolean;
  trim_padding?: number;
}


export interface Config {
  auth: {
    mode: 'online' | 'disabled';
  };
  updates: {
    auto_check: boolean;
  };
  camera: {
    source: string | number;
    width: number;
    height: number;
  };
  snapshot: {
    enabled: boolean;
    retention_days: number;
    jpeg_quality?: number;
  };
  inference: {
    model_path: string;
    processor: 'auto' | 'gpu' | 'cpu';
    confidence_threshold: number;
    fps_limit: number;
  };
  tracking: {
    line_position: number;
  };
  device_info: {
    hub_name: string;
    machine_id: string;
  };
  middleware_configured: boolean;
  uploader: {
    enabled: boolean;
    mode: 'realtime' | 'batch';
    batch_schedule: string;
    daily_time: string;
  };
  baggage_detection?: BaggageConfig;
  baggage_model_metadata?: ModelMetadata;
  model_metadata?: ModelMetadata;
}

export interface Stats {
  pending_sync_count: number;
  failed_sync_count: number;
}

export interface DuplicateBackfillStatus {
  status: 'idle' | 'running' | 'failed' | 'completed' | 'cancelled';
  is_running: boolean;
  force_resync: boolean;
  range_start: string | null;
  range_end: string | null;
  cursor_from: string | null;
  cursor_to: string | null;
  started_at: string | null;
  updated_at: string | null;
  last_error: string | null;
  updated_count_total: number;
  matched_count_total: number;
  processed_chunks: number;
}
