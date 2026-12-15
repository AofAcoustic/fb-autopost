"""Build ComfyUI API-format jobs from prompt .txt files.

    python build_jobs.py <set_folder>                 # write NN_name.json next to each .txt
    python build_jobs.py <set_folder> --send URL      # also queue them on a running ComfyUI

Each .txt file:
    ratio: 2:3
    seed: 123            (optional)

    <positive prompt>

    ---negative---
    <negative prompt>
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent


def parse(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    pos, _, neg = text.partition("---negative---")
    meta, body = {}, []
    for line in pos.strip().splitlines():
        key, sep, val = line.partition(":")
        if not body and sep and key.strip().lower() in ("ratio", "seed"):
            meta[key.strip().lower()] = val.strip()
        else:
            body.append(line)
    return {"positive": "\n".join(body).strip(), "negative": neg.strip(), **meta}


def graph(p: dict, cfg: dict, prefix: str) -> dict:
    ratio = p.get("ratio") or cfg["default_ratio"]
    if ratio not in cfg["sizes"]:
        raise ValueError(f"unknown ratio {ratio!r}; use one of {', '.join(cfg['sizes'])}")
    w, h = cfg["sizes"][ratio]
    seed = int(p["seed"]) if p.get("seed", "").isdigit() else random.randint(1, 2**48)
    ks = {"model": ["4", 0], "noise_seed": seed, "steps": cfg["steps"], "cfg": cfg["cfg"],
          "sampler_name": cfg["sampler_name"], "scheduler": cfg["scheduler"],
          "positive": ["5", 0], "negative": ["6", 0], "add_noise": "enable"}
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": cfg["unet_name"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": cfg["clip_name"], "type": cfg["clip_type"]}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": cfg["vae_name"]}},
        "4": {"class_type": "LoraLoader", "inputs": {"model": ["1", 0], "clip": ["2", 0], "lora_name": cfg["lora_name"],
                                                     "strength_model": cfg["lora_strength"],
                                                     "strength_clip": cfg["lora_strength"]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": p["positive"]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": p["negative"]}},
        "7": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "8": {"class_type": "KSamplerAdvanced", "inputs": {**ks, "latent_image": ["7", 0], "start_at_step": 0,
              "end_at_step": cfg["split_step"], "return_with_leftover_noise": "enable"}},
        "9": {"class_type": "LatentUpscaleBy", "inputs": {"samples": ["8", 0], "upscale_method": cfg["upscale_method"],
                                                          "scale_by": cfg["upscale_by"]}},
        "10": {"class_type": "KSamplerAdvanced", "inputs": {**ks, "latent_image": ["9", 0],
               "start_at_step": cfg["split_step"], "end_at_step": cfg["steps"],
               "return_with_leftover_noise": "disable"}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": prefix}},
    }


def build(folder: Path) -> list[tuple[Path, dict]]:
    """Write NN_name.json next to every NN_name.txt in folder; return [(json_path, job)]."""
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    files = sorted(Path(folder).glob("*.txt"))
    if not files:
        raise ValueError(f"no .txt prompt files in {folder}")
    out = []
    for f in files:
        p = parse(f)
        if not p["positive"] or not p["negative"]:
            raise ValueError(f"{f.name}: needs a prompt and a ---negative--- section")
        job = {"prompt": graph(p, cfg, f"{Path(folder).name}/{f.stem}")}
        path = f.with_suffix(".json")
        path.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
        json.loads(path.read_text(encoding="utf-8"))  # make sure it parses
        out.append((path, job))
    return out


def send(url: str, job: dict) -> str:
    """Queue one job on ComfyUI; return its prompt_id."""
    req = urllib.request.Request(url.rstrip("/") + "/prompt", data=json.dumps(job).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["prompt_id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ComfyUI rejected the job ({e.code}): {explain(e.read())}") from None


def explain(body: bytes) -> str:
    """Turn ComfyUI's validation error body into one readable line."""
    try:
        data = json.loads(body)
    except ValueError:
        return body.decode(errors="replace")[:500]
    parts = []
    err = data.get("error") or {}
    if isinstance(err, dict) and err.get("message"):
        parts.append(err["message"] + (f" ({err['details']})" if err.get("details") else ""))
    for node_id, ne in (data.get("node_errors") or {}).items():
        for e in ne.get("errors", []):
            parts.append(f"node {node_id} {ne.get('class_type', '')}: {e.get('message', '')} {e.get('details', '')}".strip())
    return " | ".join(parts) or json.dumps(data)[:500]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--send", metavar="URL", help="ComfyUI address, e.g. http://127.0.0.1:8188")
    args = ap.parse_args()
    try:
        jobs = build(args.folder)
    except ValueError as e:
        sys.exit(str(e))
    for path, job in jobs:
        print(f"OK  {path.name}")
        if args.send:
            print("    queued:", send(args.send, job))


if __name__ == "__main__":
    main()
