#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


def sh(cmd: List[str], cwd: Optional[Path] = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True, capture_output=True, check=check)


def log(s: str) -> None:
    print(s, flush=True)


def safe_relpath(p: Path, root: Path) -> str:
    rp = p.resolve()
    rr = root.resolve()
    if not str(rp).startswith(str(rr)):
        raise RuntimeError(f"Path escapes root: {rp}")
    return os.path.relpath(rp, rr)


def kubectl_apply_kustomize(path: Path) -> None:
    log(f"kubectl apply -k {path}")
    sh(["kubectl", "apply", "-k", str(path)])


def kubectl_delete_kustomize(path: Path) -> None:
    log(f"kubectl delete -k {path} --ignore-not-found")
    sh(["kubectl", "delete", "-k", str(path), "--ignore-not-found=true"], check=False)


def kubectl_apply_raw(path: Path) -> None:
    log(f"kubectl apply -f {path}")
    sh(["kubectl", "apply", "-f", str(path)])


def kubectl_delete_raw(path: Path) -> None:
    log(f"kubectl delete -f {path} --ignore-not-found")
    sh(["kubectl", "delete", "-f", str(path), "--ignore-not-found=true"], check=False)


def wait_deployment(name: str, ns: str, timeout: int) -> None:
    log(f"Waiting for Deployment/{name} rollout in ns={ns} timeout={timeout}s")
    sh(["kubectl", "-n", ns, "rollout", "status", f"deployment/{name}", f"--timeout={timeout}s"])


def wait_job(name: str, ns: str, timeout: int) -> None:
    # Poll for completion with timeout (kubectl wait is ok, but this gives better logs)
    deadline = time.time() + timeout
    log(f"Waiting for Job/{name} completion in ns={ns} timeout={timeout}s")
    while time.time() < deadline:
        p = sh(["kubectl", "-n", ns, "get", "job", name, "-o", "json"], check=False)
        if p.returncode != 0:
            time.sleep(5)
            continue
        j = json.loads(p.stdout)
        status = j.get("status", {})
        if status.get("succeeded", 0) >= 1:
            log("Job succeeded.")
            return
        if status.get("failed", 0) >= 1 and j.get("spec", {}).get("backoffLimit", 0) == 0:
            raise RuntimeError("Job failed (backoffLimit=0).")
        time.sleep(5)
    raise TimeoutError(f"Timed out waiting for Job/{name}")


def collect_logs(selector: str, ns: str, out_file: Path) -> None:
    out_file.parent.mkdir(parents=True, exist_ok=True)
    log(f"Collecting logs selector='{selector}' ns={ns} -> {out_file}")
    p = sh(["kubectl", "-n", ns, "get", "pods", "-l", selector, "-o", "json"], check=False)
    if p.returncode != 0:
        out_file.write_text(f"ERROR: unable to list pods: {p.stderr}\n", encoding="utf-8")
        return
    pods = json.loads(p.stdout).get("items", [])
    if not pods:
        out_file.write_text("No pods matched selector\n", encoding="utf-8")
        return

    lines = []
    for item in pods:
        pod = item["metadata"]["name"]
        lines.append(f"===== POD {pod} =====\n")
        lp = sh(["kubectl", "-n", ns, "logs", pod, "--all-containers=true"], check=False)
        if lp.returncode == 0:
            lines.append(lp.stdout)
        else:
            lines.append(f"ERROR getting logs: {lp.stderr}\n")
        lines.append("\n")

    out_file.write_text("".join(lines), encoding="utf-8")


def copy_save_item(repo_root: Path, nfs_mount: Path, src: str, dst_rel: str, out_dir: Path) -> None:
    # src is an absolute path expected to be reachable in the container (often on NFS mount)
    src_p = Path(src)
    if not src_p.is_absolute():
        raise ValueError(f"collect.save.from must be absolute path, got: {src}")

    dst_p = out_dir / dst_rel
    dst_p.parent.mkdir(parents=True, exist_ok=True)

    if src_p.exists():
        shutil.copy2(src_p, dst_p)
        log(f"Saved {src_p} -> {dst_p}")
    else:
        dst_p.write_text(f"Missing source file: {src_p}\n", encoding="utf-8")
        log(f"Missing save source: {src_p} (wrote marker at {dst_p})")


def write_env_snapshot(ns: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    # Basic cluster fingerprinting
    for name, cmd in [
        ("kubectl_version.txt", ["kubectl", "version", "--client=true", "-o", "yaml"]),
        ("nodes.txt", ["kubectl", "get", "nodes", "-o", "wide"]),
        ("gpu_pods.txt", ["kubectl", "-n", ns, "get", "pods", "-o", "wide"]),
    ]:
        p = sh(cmd, check=False)
        (out_dir / name).write_text((p.stdout or "") + (p.stderr or ""), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", required=True, help="Cloned repo root")
    ap.add_argument("--case", required=True, help="Case YAML path relative to repo root")
    ap.add_argument("--namespace", default="validation", help="K8s namespace to operate in")
    ap.add_argument("--run-id", required=True, help="Run ID used for NFS output folder")
    ap.add_argument("--nfs-results", required=True, help="Base NFS results path (absolute)")
    ap.add_argument("--nfs-mount", default="/mnt/nfs", help="NFS mount path in container")
    args = ap.parse_args()

    repo = Path(args.repo_root).resolve()
    case_path = (repo / args.case).resolve()
    ns = args.namespace
    run_id = args.run_id

    if not case_path.exists():
        raise SystemExit(f"Case file not found: {case_path}")

    case_obj: Dict[str, Any] = yaml.safe_load(case_path.read_text(encoding="utf-8")) or {}
    case_id = case_obj.get("id", Path(args.case).stem)
    ns = case_obj.get("namespace", ns)

    out_dir = Path(args.nfs_results).resolve() / run_id / case_id
    out_dir.mkdir(parents=True, exist_ok=True)

    # Store provenance
    (out_dir / "case_path.txt").write_text(args.case, encoding="utf-8")
    (out_dir / "case.yaml").write_text(case_path.read_text(encoding="utf-8"), encoding="utf-8")

    status = {"case_id": case_id, "namespace": ns, "ok": True, "steps": []}

    # Optional environment snapshot at start
    write_env_snapshot(ns, out_dir / "env")

    steps: List[Dict[str, Any]] = case_obj.get("steps", [])
    if not isinstance(steps, list) or not steps:
        raise SystemExit("Case must contain non-empty list: steps")

    for idx, step in enumerate(steps, start=1):
        name = step.get("name", f"step-{idx}")
        step_rec = {"name": name, "ok": True, "error": None}
        log(f"\n=== STEP {idx}: {name} ===")
        t0 = time.time()

        try:
            if "apply" in step:
                apply = step["apply"] or {}
                if "kustomize" in apply:
                    path = (repo / apply["kustomize"]).resolve()
                    kubectl_apply_kustomize(path)
                elif "raw" in apply:
                    path = (repo / apply["raw"]).resolve()
                    kubectl_apply_raw(path)
                else:
                    raise ValueError("apply requires kustomize or raw")

            elif "wait" in step:
                w = step["wait"] or {}
                kind = w.get("kind")
                obj_name = w.get("name")
                timeout = int(w.get("timeoutSeconds", 900))
                if not kind or not obj_name:
                    raise ValueError("wait requires kind and name")
                if kind.lower() == "deployment":
                    wait_deployment(obj_name, ns, timeout)
                elif kind.lower() == "job":
                    wait_job(obj_name, ns, timeout)
                else:
                    raise ValueError(f"Unsupported wait kind: {kind}")

            elif "collect" in step:
                c = step["collect"] or {}
                if "logs" in c and c["logs"]:
                    selector = c["logs"].get("selector")
                    if selector:
                        collect_logs(selector, ns, out_dir / "logs" / f"{name}.log.txt")

                for item in c.get("save", []) or []:
                    src = item.get("from")
                    dst = item.get("to")
                    if not src or not dst:
                        continue
                    copy_save_item(repo, Path(args.nfs_mount), src, dst, out_dir / "artifacts")

            elif "cleanup" in step:
                cl = step["cleanup"] or {}
                if "kustomize" in cl:
                    path = (repo / cl["kustomize"]).resolve()
                    kubectl_delete_kustomize(path)
                elif "raw" in cl:
                    path = (repo / cl["raw"]).resolve()
                    kubectl_delete_raw(path)
                else:
                    raise ValueError("cleanup requires kustomize or raw")

            else:
                raise ValueError(f"Unsupported step: {step}")

        except Exception as e:
            step_rec["ok"] = False
            step_rec["error"] = str(e)
            status["ok"] = False
            log(f"ERROR in step '{name}': {e}")

        step_rec["durationSeconds"] = round(time.time() - t0, 3)
        status["steps"].append(step_rec)

        # If a step failed, continue (validation wants partial results)
        # You can add a field like: step.failFast: true later.

    (out_dir / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    log(f"\nWrote status: {out_dir}/status.json")

    if not status["ok"]:
        sys.exit(2)


if __name__ == "__main__":
    main()