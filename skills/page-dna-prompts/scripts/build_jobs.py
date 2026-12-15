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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--send", metavar="URL", help="ComfyUI address, e.g. http://127.0.0.1:8188")
    args = ap.parse_args()
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    files = sorted(args.folder.glob("*.txt"))
    if not files:
        sys.exit(f"no .txt prompt files in {args.folder}")
    for f in files:
        p = parse(f)
        if not p["positive"] or not p["negative"]:
            sys.exit(f"{f.name}: needs a prompt and a ---negative--- section")
        job = {"prompt": graph(p, cfg, f"{args.folder.name}/{f.stem}")}
        out = f.with_suffix(".json")
        out.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
        json.loads(out.read_text(encoding="utf-8"))  # make sure it parses
        print(f"OK  {out.name}")
        if args.send:
            req = urllib.request.Request(args.send.rstrip("/") + "/prompt", data=json.dumps(job).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                print("    queued:", json.loads(r.read()).get("prompt_id"))


if __name__ == "__main__":
    main()
