

AI Factory Validation (Argo + Git + NFS)

This system provides repeatable AI Factory validation runs on prebuilt Kubernetes clusters using:
	•	Argo Workflows for orchestration + UI
	•	Git as the source of truth for manifests + test cases
	•	NFS (RWX PVC) for datasets, checkpoints, and run outputs

You install a bootstrap Helm chart once per cluster. Then you trigger validation runs from the Argo UI by selecting a suite.

⸻

Repositories

Repo A — Bootstrap (installed in each cluster)

ai-factory-validation-bootstrap/
	•	Helm chart that installs:
	•	Argo Workflows (controller + argo-server UI)
	•	validation namespace, ServiceAccount, RBAC
	•	ConfigMaps (Git repo URL/ref + NFS config)
	•	WorkflowTemplates: suite-runner, test-runner
	•	Optional Ingress to access Argo UI

Repo B — Validation Catalog (pulled at runtime)

ai-factory-validation/
	•	Contains:
	•	Template manifests (Kustomize base + overlays)
	•	Test cases (tests/cases/*.yaml)
	•	Suites (tests/suites/*.yaml)
	•	Optional helper scripts/configs (no cluster install needed)

Argo clones Repo B at a specific Git ref for each run.

⸻

1) NFS conventions

A single RWX PVC (backed by NFS) must exist in the cluster (or be provided by CSI + RWX storage class).

We use NFS for:
	•	datasets/ prompts/data
	•	checkpoints/ model weights & training outputs
	•	results/ per-run artifacts and logs

Recommended NFS layout:

/mnt/nfs/datasets/
/mnt/nfs/checkpoints/
/mnt/nfs/results/<run-id>/<case-id>/

Important: The bootstrap chart mounts the PVC into workflow pods at:
	•	mountPath: /mnt/nfs (configurable)
	•	results base path: /mnt/nfs/results (configurable)

⸻

2) Validation Catalog repo structure (Repo B)

Use this structure (recommended):

ai-factory-validation/
  manifests/
    inference/
      vllm/
        base/
          kustomization.yaml
          deployment.yaml
          service.yaml
        overlays/
          h100-8x/
            kustomization.yaml
            patch-resources.yaml
            patch-nodeselector.yaml

    perf/
      genai-perf/
        base/
          kustomization.yaml
          job.yaml
        overlays/
          ttft/
            kustomization.yaml
            patch-args.yaml

    training/
      sft/
        base/
        overlays/
      pretrain-smoke/
        base/
        overlays/

  tests/
    cases/
      infer_vllm_llama70b_h1008x.yaml
      perf_genai_ttft.yaml
      sft_lora_smoke.yaml
    suites/
      smoke.yaml
      full.yaml

Why this structure?
	•	manifests/ = reusable “templates” (bases + overlays)
	•	tests/cases/ = executable validation definitions referencing manifests
	•	tests/suites/ = groups of cases for one-click runs

⸻

3) How to create template manifests (Kustomize approach)

3.1 Create a “base”

A base is the generic version of your workload.

Example:
manifests/inference/vllm/base/

kustomization.yaml

resources:
  - deployment.yaml
  - service.yaml

deployment.yaml contains:
	•	image, ports, args/env
	•	NFS volume mount
	•	default GPU limit (can be patched)

Keep base minimal and patch everything that varies.

⸻

3.2 Create overlays for variants

Overlays patch the base for specific configurations like:
	•	GPU count (1, 2, 4, 8)
	•	nodeSelector (H100 vs H200)
	•	MIG settings
	•	tensor parallel size
	•	tolerations, runtimeClass, NCCL env, etc.

Example overlay:
manifests/inference/vllm/overlays/h100-8x/

kustomization.yaml

resources:
  - ../../base
patchesStrategicMerge:
  - patch-resources.yaml
  - patch-nodeselector.yaml

patch-resources.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: vllm-server
spec:
  template:
    spec:
      containers:
        - name: vllm
          resources:
            limits:
              nvidia.com/gpu: "8"
          env:
            - name: TENSOR_PARALLEL_SIZE
              value: "8"

This pattern avoids duplicating full YAML per test case.

⸻

4) How to define test cases (Repo B)

A test case is a small YAML that tells Argo:
	•	which manifests to apply
	•	what to wait for
	•	how to collect logs and artifacts
	•	how to cleanup

4.1 Test case format

Example: tests/cases/perf_genai_ttft.yaml

id: perf-genai-ttft
namespace: validation

steps:
  - name: apply-perf-job
    apply:
      kustomize: manifests/perf/genai-perf/overlays/ttft

  - name: wait-job
    wait:
      kind: Job
      name: genai-perf
      timeoutSeconds: 1800

  - name: collect-logs
    collect:
      logs:
        selector: "job-name=genai-perf"
      save:
        - from: "/mnt/nfs/results/genai-perf.json"
          to: "genai-perf.json"

  - name: cleanup
    cleanup:
      kustomize: manifests/perf/genai-perf/overlays/ttft

Supported step types (v1)
	•	apply.kustomize: <path> or apply.raw: <yaml or folder>
	•	wait: Deployment or Job
	•	collect.logs.selector
	•	collect.save (copies files from known paths into case artifact folder)
	•	cleanup.kustomize/raw

⸻

5) How to define suites (Repo B)

A suite is just a list of case paths.

Example: tests/suites/smoke.yaml

id: smoke
cases:
  - tests/cases/infer_vllm_llama70b_h1008x.yaml
  - tests/cases/perf_genai_ttft.yaml

You can also use a suite directory:
	•	tests/suites/smoke/ with *.yaml case files inside

⸻

6) How Argo uses Git + NFS

6.1 What happens when you run suite-runner
	1.	Argo workflow pod clones Repo B:
	•	git clone <repoUrl>
	•	git checkout <git_ref>
	2.	It expands the suite into a JSON list of case YAML paths.
	3.	It fans out case execution (parallelism configurable).
	4.	Each case execution:
	•	applies manifests (kubectl apply -k ...)
	•	waits for readiness
	•	collects logs/artifacts
	•	writes results into:

/mnt/nfs/results/<run-id>/<case-id>/
  case.yaml
  status.json
  logs/
  artifacts/
  env/


	5.	The Argo UI shows status per case and logs per step.

6.2 Why NFS is used here
	•	Large data doesn’t belong in Git.
	•	Results must persist after pods finish.
	•	NFS is shared and accessible for offline analysis/reporting.

⸻

7) Installing the bootstrap chart (Repo A)

7.1 Prepare values

Create values.prod.yaml:

namespace:
  argo: argo
  validation: validation

git:
  repoUrl: "https://github.com/<org>/ai-factory-validation.git"
  defaultRef: "main"
  suiteRoot: "tests/suites"

nfs:
  pvcName: "nfs-rwx"
  mountPath: "/mnt/nfs"
  paths:
    tests: "/mnt/nfs/tests"
    datasets: "/mnt/nfs/datasets"
    checkpoints: "/mnt/nfs/checkpoints"
    results: "/mnt/nfs/results"

ingress:
  enabled: false

7.2 Install

cd ai-factory-validation-bootstrap
helm dependency update
helm upgrade --install ai-factory-validation . \
  -n argo --create-namespace \
  -f values.prod.yaml

7.3 Verify

kubectl -n argo get pods
kubectl -n validation get workflowtemplates


⸻

8) Accessing Argo UI

Option A: Port-forward

kubectl -n argo port-forward svc/argo-workflows-server 2746:2746

Open:
	•	http://localhost:2746

Option B: Ingress

Enable Ingress in values and re-install.

⸻

9) Running validation workflows

9.1 Run from Argo UI (recommended)
	1.	Open Argo UI
	2.	Go to Workflow Templates
	3.	Select suite-runner
	4.	Click Submit
	5.	Provide parameters:
	•	suite_path: tests/suites/smoke.yaml (or tests/suites/full.yaml)
	•	git_ref: main (or a commit SHA)
	•	run_id: blank (auto-generated) or specify your own

Click Create.

Outputs

Check NFS:

/mnt/nfs/results/<run-id>/


⸻

9.2 Run from CLI (optional)

If you have argo CLI:

argo submit --namespace validation --from wftmpl/suite-runner \
  -p suite_path=tests/suites/smoke.yaml \
  -p git_ref=main

Or apply a Workflow manifest that references the template.

⸻

10) Creating your first end-to-end flow (recommended sequence)
	1.	Start with one inference base + overlay:
	•	manifests/inference/vllm/base
	•	manifests/inference/vllm/overlays/h100-1x
	2.	Add one perf job base + overlay:
	•	manifests/perf/genai-perf/base
	•	manifests/perf/genai-perf/overlays/ttft
	3.	Create 2 cases:
	•	deploy inference + wait deployment
	•	run genai-perf + wait job + collect results
	4.	Create suite smoke.yaml referencing those two cases
	5.	Trigger suite-runner from Argo UI

⸻

11) Best practices (high value for validation)

Use commit SHA for reproducibility

When running official validation:
	•	set git_ref to a commit SHA, not main

Store a run “fingerprint”

Each case already writes:
	•	env/ snapshot (nodes, kubectl version, pod list)
Extend this later to include:
	•	GPU driver/CUDA versions
	•	NCCL test output
	•	DCGM metrics snapshot

Keep overlays small

Overlays should patch only:
	•	GPU count/resources
	•	node selectors/tolerations
	•	model ID / TP / server args
Everything else belongs in base.

⸻

12) Troubleshooting

Workflow cannot apply resources
	•	Check RBAC in validation namespace
	•	Confirm ServiceAccount: ai-factory-validation-sa
	•	Confirm Argo controller is running

NFS paths not writable
	•	verify PVC is RWX and mounted
	•	check permissions on NFS export

Kustomize apply fails
	•	confirm kustomization.yaml exists in the target path
	•	run locally:

kubectl apply -k manifests/inference/vllm/overlays/h100-8x
