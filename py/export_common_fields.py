#!/usr/bin/env python3
"""
Export selected fields from kakaku_multi/kakaku_url JSONs into CSVs.
- Target columns are fixed by SELECTED_COLUMNS below (order preserved).
- Nested fields (画面サイズ/重量/OS種類?/内蔵メモリ(ROM)?/充電器・充電ケーブル/外部メモリタイプ/画面解像度) are pulled from detailed_specs/basic_specs when needed.
- image_paths outputs only the part after images/ (multiple paths are ; separated).
"""

import csv
import json
import re
from pathlib import Path
from typing import Dict, Iterable, List

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILES: Dict[str, Path] = {
    "kakaku_multi": BASE_DIR / "data" / "kakaku_multi" / "kakaku_multi_variant.json",
    "kakaku_url": BASE_DIR / "data" / "kakaku_url" / "kakaku_url_data.json",
}

# 出力カラム（順番固定）
SELECTED_COLUMNS: List[str] = [
    "kakakucom_id",
    "model_number",  # 対応表の型番（存在しない場合は空）
    "url",
    "scraped_at",
    "product_name",
    "maker",
    "series",
    "carrier",
    "画面サイズ",
    "重量",
    "プリインストールOS",
    "内蔵メモリ(ROM)?",
    "充電器・充電ケーブル",
    "外部メモリタイプ",
    "画面解像度",
    "release_date",
    "image_paths",
]


def load_json(path: Path) -> List[dict]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_mapping(path: Path) -> dict:
    mapping = {}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            kakaku_id = row.get("kakakucom_id") or row.get("kakakucom_ID")
            model_no = row.get("model_number") or row.get("model_name") or row.get("model")
            if kakaku_id:
                mapping[kakaku_id] = model_no or ""
    return mapping


def normalise_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value if value is not None else ""


def _extract_image_paths(value):
    """images/ 以降のパスのみ抽出し、複数は ; 区切り。"""
    paths = []
    if isinstance(value, dict):
        values = value.values()
    elif isinstance(value, list):
        values = value
    else:
        values = [value]
    for v in values:
        if isinstance(v, str) and "images/" in v:
            paths.append(v.split("images/", 1)[1])
    return ";".join(paths)


def _from_nested(record: dict, keys, sections=None):
    """Helper to search nested detailed/basic specs."""
    if not sections:
        sections = []
    # direct top-level
    for k in keys:
        if record.get(k):
            return record[k]
    # detailed_specs flat
    detailed = record.get("detailed_specs")
    if isinstance(detailed, dict):
        for k in keys:
            if detailed.get(k):
                return detailed[k]
        for v in detailed.values():
            if isinstance(v, dict):
                for k in keys:
                    if v.get(k):
                        return v[k]
    # basic_specs
    basic = record.get("basic_specs")
    if isinstance(basic, dict):
        for k in keys:
            if basic.get(k):
                return basic[k]
    return ""


_KAKAKU_ID_RE = re.compile(r"^[MK]\d{10}$")


def _looks_like_kakaku_id(value: str) -> bool:
    return bool(_KAKAKU_ID_RE.match(value))


def extract_display_size(record: dict) -> str:
    return _from_nested(record, ["display_size", "画面サイズ"])


def extract_weight(record: dict) -> str:
    return _from_nested(record, ["weight", "重量"])


def extract_os_type(record: dict) -> str:
    return _from_nested(record, ["os", "OS種類", "OS種類?"])


def extract_rom(record: dict) -> str:
    return _from_nested(record, ["内蔵メモリ(ROM)?", "内蔵メモリ(ROM)", "ストレージ容量"])


def extract_charger(record: dict) -> str:
    return _from_nested(record, ["充電器・充電ケーブル"])


def extract_external_memory(record: dict) -> str:
    return _from_nested(record, ["外部メモリタイプ", "本体カードスロット"])


def extract_display_resolution(record: dict) -> str:
    return _from_nested(record, ["display_resolution", "画面解像度"])


def build_row(record: dict, mapping: dict) -> dict:
    row = {}
    kakaku_id = record.get("kakakucom_id") or ""
    raw_model_number = record.get("model_number") or ""
    if not kakaku_id and raw_model_number and _looks_like_kakaku_id(raw_model_number):
        # kakaku_multi では model_number にIDが入っているケースがある
        kakaku_id = raw_model_number
        raw_model_number = ""
    row["kakakucom_id"] = kakaku_id
    # mapping から型番を補完
    row["model_number"] = raw_model_number or mapping.get(kakaku_id, "")
    row["url"] = record.get("url", "")
    row["scraped_at"] = record.get("scraped_at", "")
    # product_name が無ければ variant_name を使用
    row["product_name"] = record.get("product_name") or record.get("variant_name", "")
    row["maker"] = record.get("maker", "")
    row["series"] = record.get("series", "")
    row["carrier"] = record.get("carrier", "")
    row["画面サイズ"] = extract_display_size(record)
    row["重量"] = extract_weight(record)
    row["プリインストールOS"] = extract_os_type(record)
    row["内蔵メモリ(ROM)?"] = extract_rom(record)
    row["充電器・充電ケーブル"] = extract_charger(record)
    row["外部メモリタイプ"] = extract_external_memory(record)
    row["画面解像度"] = extract_display_resolution(record)
    row["release_date"] = record.get("release_date", "")
    row["image_paths"] = _extract_image_paths(record.get("image_paths", ""))
    return row


def write_csv(records: Iterable[dict], out_path: Path, mapping: dict) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=SELECTED_COLUMNS)
        writer.writeheader()
        for record in records:
            row = build_row(record, mapping)
            writer.writerow(row)


def main() -> None:
    datasets = {name: load_json(path) for name, path in DATA_FILES.items()}
    mapping = load_mapping(BASE_DIR / "data" / "model_kakaku_id_mapping.csv")

    for name, data in datasets.items():
        out_path = DATA_FILES[name].with_suffix("").with_name(f"{name}_common_fields.csv")
        write_csv(data, out_path, mapping)
        print(f"Wrote {out_path} ({len(data)} rows, {len(SELECTED_COLUMNS)} columns)")

    combined_records = []
    for name in ("kakaku_multi", "kakaku_url"):
        combined_records.extend(datasets.get(name, []))
    combined_out = BASE_DIR / "data" / "kakaku_common_fields_combined.csv"
    write_csv(combined_records, combined_out, mapping)
    print(f"Wrote {combined_out} ({len(combined_records)} rows, {len(SELECTED_COLUMNS)} columns)")


if __name__ == "__main__":
    main()
