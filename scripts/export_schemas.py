#!/usr/bin/env python3
"""
Export Pydantic models to JSON Schema for TypeScript/JavaScript integration.

Usage:
    python scripts/export_schemas.py
    python scripts/export_schemas.py --output-dir schemas/
    python scripts/export_schemas.py --verify
"""

import json
import os
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.models.ipc_contracts import (
    WorkerStatus, BlockResult, BatchResult, ScanRequest,
    RepairRequest, RepairResponse, PipelineConfig, InputBatch,
    RecoverResponse, RecoveredFileEntry, CorruptionManifest, ManifestEntry,
    CorruptRegion, ResurrectBatchRequest, ResurrectBatchResponse,
    FileListingResponse, FileListingEntry, RecoveryReport,
)

ALL_MODELS = [
    WorkerStatus, BlockResult, BatchResult, ScanRequest,
    RepairRequest, RepairResponse, PipelineConfig, InputBatch,
    RecoverResponse, RecoveredFileEntry, CorruptionManifest, ManifestEntry,
    CorruptRegion, ResurrectBatchRequest, ResurrectBatchResponse,
    FileListingResponse, FileListingEntry, RecoveryReport,
]


def export_schemas(output_dir: str = "schemas", verify: bool = False):
    """Export all Pydantic models to JSON Schema files."""
    import tempfile
    import filecmp

    committed_dir = Path(output_dir)

    if verify:
        # Generate to a temp dir and diff against committed files — do not overwrite.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_results: list[tuple[str, int, Path]] = []
            for model in ALL_MODELS:
                schema = model.model_json_schema()
                schema_file = tmp_path / f"{model.__name__}.json"
                with open(schema_file, "w") as f:
                    json.dump(schema, f, indent=2)
                field_count = len(schema.get("properties", {}))
                tmp_results.append((model.__name__, field_count, schema_file))

            print("\n--- Verification (diff vs committed) ---")
            mismatches: list[str] = []
            for name, count, tmp_file in tmp_results:
                committed = committed_dir / f"{name}.json"
                if not committed.exists():
                    mismatches.append(f"missing committed {committed}")
                    print(f"  ✗ {name}: missing committed file {committed}")
                    continue
                # Validate schema shape
                with open(tmp_file) as f:
                    loaded = json.load(f)
                if "properties" not in loaded or count == 0:
                    mismatches.append(f"{name}: invalid schema")
                    continue
                if not filecmp.cmp(str(tmp_file), str(committed), shallow=False):
                    mismatches.append(f"stale {committed}")
                    print(f"  ✗ {name}: STALE — committed differs from generated (run python scripts/export_schemas.py)")
                else:
                    print(f"  ✓ {name}: matches committed ({count} fields)")

            if mismatches:
                print(f"\n✗ Verification failed: {len(mismatches)} mismatch(es)")
                for m in mismatches:
                    print(f"    - {m}")
                # Also report if generated set differs from committed set
                committed_names = {p.stem for p in committed_dir.glob("*.json")}
                generated_names = {m.__name__ for m in ALL_MODELS}
                extra = committed_names - generated_names
                if extra:
                    print(f"  Note: committed extra JSONs not in ALL_MODELS: {extra}")
                sys.exit(1)

            print(f"\nAll {len(tmp_results)} schemas verified against committed.")
            # Return tmp results for caller inspection
            return [(n, c, str(committed_dir / f"{n}.json")) for n, c, _ in tmp_results]

    # Normal export (no verify) — write to output_dir
    out = committed_dir
    out.mkdir(parents=True, exist_ok=True)
    
    results = []
    
    for model in ALL_MODELS:
        schema = model.model_json_schema()
        schema_file = out / f"{model.__name__}.json"
        
        with open(schema_file, "w") as f:
            json.dump(schema, f, indent=2)
        
        field_count = len(schema.get("properties", {}))
        results.append((model.__name__, field_count, str(schema_file)))
        print(f"  ✓ {model.__name__}: {field_count} fields → {schema_file}")
    
    return results


def generate_typescript_types(output_dir: str = "schemas"):
    """Generate TypeScript type definitions from JSON Schema."""
    out = Path(output_dir)
    ts_file = out / "ipc_types.ts"
    
    lines = [
        "// Auto-generated from Pydantic models — DO NOT EDIT MANUALLY",
        "// Run: python scripts/export_schemas.py",
        "",
    ]
    
    for model in ALL_MODELS:
        schema = model.model_json_schema()
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        
        lines.append(f"export interface {model.__name__} {{")
        for field_name, field_schema in props.items():
            ts_type = _json_schema_to_ts(field_schema, required_field=(field_name in required))
            optional = "" if field_name in required else "?"
            lines.append(f"  {field_name}{optional}: {ts_type};")
        lines.append("}")
        lines.append("")
    
    with open(ts_file, "w") as f:
        f.write("\n".join(lines))
    
    print(f"  ✓ TypeScript types → {ts_file}")
    return str(ts_file)


def _json_schema_to_ts(schema: dict, required_field: bool = True) -> str:
    """Convert a JSON Schema property to a TypeScript type string."""
    if "type" in schema:
        t = schema["type"]
        if t == "string":
            if "enum" in schema:
                return " | ".join(f'"{e}"' for e in schema["enum"])
            if "pattern" in schema:
                return "string"
            return "string"
        elif t == "integer" or t == "number":
            return "number"
        elif t == "boolean":
            return "boolean"
        elif t == "array":
            items = schema.get("items", {})
            return f"Array<{_json_schema_to_ts(items)}>"
        elif t == "object":
            return "Record<string, unknown>"
        elif t == "null":
            return "null"
    
    if "anyOf" in schema:
        types = [_json_schema_to_ts(s) for s in schema["anyOf"]]
        return " | ".join(types)
    
    if "allOf" in schema:
        types = [_json_schema_to_ts(s) for s in schema["allOf"]]
        return " & ".join(types)
    
    return "unknown"


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Export Pydantic models to JSON Schema")
    parser.add_argument("--output-dir", default="schemas", help="Output directory")
    parser.add_argument("--verify", action="store_true", help="Verify exported schemas")
    parser.add_argument("--typescript", action="store_true", help="Generate TypeScript types")
    args = parser.parse_args()
    
    print("Exporting Pydantic schemas...")
    export_schemas(args.output_dir, verify=args.verify)
    
    if args.typescript:
        generate_typescript_types(args.output_dir)
    
    print("Done.")
