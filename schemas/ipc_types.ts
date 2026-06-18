// Auto-generated from Pydantic models — DO NOT EDIT MANUALLY
// Run: python scripts/export_schemas.py

export interface WorkerStatus {
  level: string;
  message: string;
  worker_pid: number;
}

export interface BatchResult {
  results: Array<Array<unknown>>;
}

export interface ScanRequest {
  image_path: string;
  output_dir: string;
  use_genetic?: boolean;
}

export interface RepairRequest {
  file_path: string;
  file_type: string;
}

export interface RepairResponse {
  success: boolean;
  message: string;
  score?: number | null;
  output_path?: string | null;
}

export interface PipelineConfig {
  num_workers?: number;
  chunk_size?: number;
  max_ram_mb_per_worker?: number;
}
