// Auto-generated from Pydantic models — DO NOT EDIT MANUALLY
// Run: python scripts/export_schemas.py

export interface WorkerStatus {
  level: string;
  message: string;
  worker_pid: number;
}

export interface BlockResult {
  block_index: number;
  label: number;
  data?: string | null;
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

export interface InputBatch {
  chunk_id: number;
  blocks?: Array<Array<unknown>>;
  shutdown?: boolean;
}

export interface RecoverResponse {
  healthy_count: number;
  corrupted_count: number;
  unrecoverable_count: number;
  output_dir: string;
  manifest_path: string;
  files?: Array<unknown>;
}

export interface RecoveredFileEntry {
  filename: string;
  type: string;
  integrity: number;
  bucket: string;
  path: string;
}

export interface CorruptionManifest {
  version?: string;
  output_dir: string;
  entries?: Array<unknown>;
}

export interface ManifestEntry {
  source_path: string;
  file_type: string;
  integrity: number;
  size_bytes: number;
  corrupt_regions?: Array<unknown>;
  damage_hints?: Array<string>;
  repair_attempts?: Array<string>;
}

export interface CorruptRegion {
  offset: number;
  length: number;
  region_type: string;
  description: string;
}

export interface ResurrectBatchRequest {
  output_dir: string;
  integrity_threshold?: number;
  rules_only?: boolean;
  include_unrecoverable?: boolean;
  file_paths?: Array<string> | null;
}

export interface ResurrectBatchResponse {
  attempted: number;
  resurrected: number;
  still_broken: number;
  results?: Array<unknown>;
}

export interface FileListingResponse {
  output_dir: string;
  healthy?: Array<unknown>;
  corrupted?: Array<unknown>;
  unrecoverable?: Array<unknown>;
  resurrected?: Array<unknown>;
  still_broken?: Array<unknown>;
}

export interface FileListingEntry {
  filename: string;
  path: string;
  bucket: string;
  file_type?: string;
  integrity?: number;
}

export interface RecoveryReport {
  output_dir: string;
  source_image_hash?: string | null;
  healthy_count?: number;
  corrupted_count?: number;
  unrecoverable_count?: number;
  resurrected_count?: number;
  still_broken_count?: number;
  manifest_path?: string;
  audit_path?: string | null;
}
