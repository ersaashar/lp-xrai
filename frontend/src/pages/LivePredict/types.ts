export interface InferenceDetection {
  bbox: [number, number, number, number];
  class: string;
  confidence: number;
  track_id: number;
}

export interface InferenceSocketPayload {
  detections?: InferenceDetection[];
  count?: number;
  line_x?: number;
  baggage_detections?: InferenceDetection[];
  baggage_count?: number;
  show_baggage_boxes?: boolean;
  type?: string;
  message?: string;
}

export interface DeviceInfo {
  hub_name: string;
  machine_id: string;
}
