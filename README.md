Alright — here’s a solid plan + a working Helm chart skeleton you can drop into a repo and start iterating. This installs Argo Workflows + RBAC + Config + WorkflowTemplates + optional Ingress exactly as you listed.

Below I’m giving you:
	1.	What gets installed
	2.	Chart structure
	3.	Copy-paste files (values + templates)
	4.	How to install/verify
	5.	What you’ll customize next (genai-perf/SFT/pretrain)

⸻

1) What the Helm chart installs

Chart name: ai-factory-validation-bootstrap

Components
	1.	Argo Workflows (controller + argo-server UI)
	•	Installed as a Helm dependency (argo-helm) or optionally skipped if already present.
	2.	RBAC
	•	A validation namespace
	•	A ServiceAccount used by workflows
	•	Role/RoleBinding allowing Argo workflows to create Jobs/Deployments/Pods/Services/etc in validation
	3.	ConfigMaps / Secrets
	•	ConfigMap with Git repo URL + default ref + suite root
	•	ConfigMap with NFS PVC + mount path + standard folders
	•	Optional secret reference for Git credentials (token/ssh)
	4.	WorkflowTemplates
	•	suite-runner: clones Git, finds suite, expands test list, submits test-runner per test (initially sequential; easy to parallelize later)
	•	test-runner: placeholder to run genai-perf / SFT / pretrain based on test YAML “kind”
	5.	Optional Ingress
	•	Exposes Argo server UI

⸻

2) Repo / chart structure

ai-factory-validation-bootstrap/
  Chart.yaml
  values.yaml
  charts/                      # (optional, if you vendor dependencies)
  templates/
    _helpers.tpl
    namespace.yaml
    serviceaccount.yaml
    rbac.yaml
    configmap-git.yaml
    configmap-nfs.yaml
    workflowtemplate-suite-runner.yaml
    workflowtemplate-test-runner.yaml
    ingress-argo-server.yaml


⸻

3) Copy-paste chart files

Chart.yaml

apiVersion: v2
name: ai-factory-validation-bootstrap
description: Bootstrap Argo Workflows + validation runner templates for AI Factory validation
type: application
version: 0.1.0
appVersion: "0.1.0"

dependencies:
  - name: argo-workflows
    version: 0.45.0
    repository: https://argoproj.github.io/argo-helm
    condition: argoWorkflows.enabled

Note: argo-workflows chart version may differ in your env. You can pin whatever your org approves.

⸻

values.yaml

namespace:
  argo: argo
  validation: validation

argoWorkflows:
  enabled: true
  # Values passed into argo-workflows dependency chart:
  values:
    server:
      enabled: true
      # serviceType: ClusterIP
    controller:
      metricsConfig:
        enabled: true
    workflow:
      serviceAccount:
        create: false # we create our own SA
        name: ai-factory-validation-sa

rbac:
  clusterWide: false # set true if you need cross-namespace resource ops

git:
  repoUrl: "https://github.com/your-org/ai-factory-validation.git"
  defaultRef: "main"
  suiteRoot: "suites"
  # Optional secret holding credentials (token/ssh). If empty, assumes public or pre-auth.
  credentialsSecretName: ""
  # If using HTTPS token auth, you can mount it as env var in clone step
  tokenKey: "token" # key inside secret data

nfs:
  pvcName: "nfs-rwx"
  mountPath: "/mnt/nfs"
  paths:
    tests: "/mnt/nfs/tests"
    datasets: "/mnt/nfs/datasets"
    checkpoints: "/mnt/nfs/checkpoints"
    results: "/mnt/nfs/results"

workflow:
  image:
    # This image just needs: bash, git, python3, yq (optional). You can swap to your internal image.
    # I’m keeping it generic; you can build a small “runner” image later.
    repository: "python"
    tag: "3.11-slim"
  ttlSecondsAfterFinished: 86400
  defaultParallelism: 4

ingress:
  enabled: false
  className: "nginx"
  host: "argo.example.com"
  path: "/"
  tls:
    enabled: false
    secretName: ""


⸻

templates/_helpers.tpl

{{- define "aifv.name" -}}
ai-factory-validation
{{- end -}}

{{- define "aifv.validationNamespace" -}}
{{- .Values.namespace.validation -}}
{{- end -}}

{{- define "aifv.argoNamespace" -}}
{{- .Values.namespace.argo -}}
{{- end -}}

{{- define "aifv.saName" -}}
ai-factory-validation-sa
{{- end -}}


⸻

templates/namespace.yaml

apiVersion: v1
kind: Namespace
metadata:
  name: {{ include "aifv.validationNamespace" . }}


⸻

templates/serviceaccount.yaml

apiVersion: v1
kind: ServiceAccount
metadata:
  name: {{ include "aifv.saName" . }}
  namespace: {{ include "aifv.validationNamespace" . }}


⸻

templates/rbac.yaml

{{- if not .Values.rbac.clusterWide }}
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: ai-factory-validation-role
  namespace: {{ include "aifv.validationNamespace" . }}
rules:
  - apiGroups: [""]
    resources: ["pods","pods/log","services","configmaps","secrets","events","persistentvolumeclaims"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["apps"]
    resources: ["deployments","replicasets","daemonsets","statefulsets"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["batch"]
    resources: ["jobs","cronjobs"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["argoproj.io"]
    resources: ["workflows","workflowtemplates"]
    verbs: ["get","list","watch","create","update","patch","delete"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: ai-factory-validation-rb
  namespace: {{ include "aifv.validationNamespace" . }}
subjects:
  - kind: ServiceAccount
    name: {{ include "aifv.saName" . }}
    namespace: {{ include "aifv.validationNamespace" . }}
roleRef:
  kind: Role
  name: ai-factory-validation-role
  apiGroup: rbac.authorization.k8s.io
{{- else }}
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: ai-factory-validation-cr
rules:
  - apiGroups: [""]
    resources: ["pods","pods/log","services","configmaps","secrets","events","persistentvolumeclaims","namespaces"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["apps"]
    resources: ["deployments","replicasets","daemonsets","statefulsets"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["batch"]
    resources: ["jobs","cronjobs"]
    verbs: ["get","list","watch","create","update","patch","delete"]
  - apiGroups: ["argoproj.io"]
    resources: ["workflows","workflowtemplates"]
    verbs: ["get","list","watch","create","update","patch","delete"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: ai-factory-validation-crb
subjects:
  - kind: ServiceAccount
    name: {{ include "aifv.saName" . }}
    namespace: {{ include "aifv.validationNamespace" . }}
roleRef:
  kind: ClusterRole
  name: ai-factory-validation-cr
  apiGroup: rbac.authorization.k8s.io
{{- end }}


⸻

templates/configmap-git.yaml

apiVersion: v1
kind: ConfigMap
metadata:
  name: ai-factory-validation-git
  namespace: {{ include "aifv.validationNamespace" . }}
data:
  repoUrl: {{ .Values.git.repoUrl | quote }}
  defaultRef: {{ .Values.git.defaultRef | quote }}
  suiteRoot: {{ .Values.git.suiteRoot | quote }}
  credentialsSecretName: {{ .Values.git.credentialsSecretName | quote }}
  tokenKey: {{ .Values.git.tokenKey | quote }}


⸻

templates/configmap-nfs.yaml

apiVersion: v1
kind: ConfigMap
metadata:
  name: ai-factory-validation-nfs
  namespace: {{ include "aifv.validationNamespace" . }}
data:
  pvcName: {{ .Values.nfs.pvcName | quote }}
  mountPath: {{ .Values.nfs.mountPath | quote }}
  testsPath: {{ .Values.nfs.paths.tests | quote }}
  datasetsPath: {{ .Values.nfs.paths.datasets | quote }}
  checkpointsPath: {{ .Values.nfs.paths.checkpoints | quote }}
  resultsPath: {{ .Values.nfs.paths.results | quote }}


⸻

templates/workflowtemplate-suite-runner.yaml

This version is intentionally “day-1 reliable”: it clones Git and runs tests sequentially by calling the test-runner template. You can parallelize later.

apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata:
  name: suite-runner
  namespace: {{ include "aifv.validationNamespace" . }}
spec:
  serviceAccountName: {{ include "aifv.saName" . }}
  ttlStrategy:
    secondsAfterCompletion: {{ .Values.workflow.ttlSecondsAfterFinished }}
  entrypoint: main
  arguments:
    parameters:
      - name: suite_path
        value: "{{ .Values.git.suiteRoot }}/smoke"   # override in UI
      - name: git_ref
        value: "{{ .Values.git.defaultRef }}"
      - name: run_id
        value: ""
  templates:
    - name: main
      steps:
        - - name: run-suite
            template: run-suite

    - name: run-suite
      inputs:
        parameters:
          - name: suite_path
          - name: git_ref
          - name: run_id
      container:
        image: "{{ .Values.workflow.image.repository }}:{{ .Values.workflow.image.tag }}"
        command: ["bash","-lc"]
        env:
          - name: GIT_REPO_URL
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-git
                key: repoUrl
          - name: DEFAULT_REF
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-git
                key: defaultRef
          - name: NFS_RESULTS
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-nfs
                key: resultsPath
          - name: CREDS_SECRET
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-git
                key: credentialsSecretName
          - name: TOKEN_KEY
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-git
                key: tokenKey
        volumeMounts:
          - name: nfs
            mountPath: {{ .Values.nfs.mountPath }}
        args:
          - |
            set -euo pipefail
            apt-get update && apt-get install -y --no-install-recommends git ca-certificates jq && rm -rf /var/lib/apt/lists/*
            python -V

            RUN_ID="{{`{{inputs.parameters.run_id}}`}}"
            if [ -z "${RUN_ID}" ]; then
              RUN_ID="run-$(date +%Y%m%d-%H%M%S)"
            fi

            REF="{{`{{inputs.parameters.git_ref}}`}}"
            SUITE="{{`{{inputs.parameters.suite_path}}`}}"

            echo "RunID: ${RUN_ID}"
            echo "Suite: ${SUITE}"
            echo "Ref:   ${REF}"

            WORKDIR="$(mktemp -d)"
            cd "${WORKDIR}"

            # Optional: if using HTTPS token secret, you can extend this section to inject credentials.
            # For now, assume repo is reachable (public/internal network).
            git clone "${GIT_REPO_URL}" repo
            cd repo
            git checkout "${REF}"

            OUTDIR="${NFS_RESULTS}/${RUN_ID}"
            mkdir -p "${OUTDIR}"
            echo "${REF}" > "${OUTDIR}/git_ref.txt"
            echo "${SUITE}" > "${OUTDIR}/suite_path.txt"

            # Suite can be either:
            #  - a folder containing test yamls
            #  - a yaml file listing test case paths (json/yaml list)
            if [ -d "${SUITE}" ]; then
              TESTS=$(ls -1 "${SUITE}"/*.yaml 2>/dev/null || true)
            else
              # Expect the suite file contains a JSON list for day-1 simplicity (you can enhance later)
              # Example: ["tests/inference/a.yaml", "tests/perf/b.yaml"]
              TESTS=$(cat "${SUITE}" | jq -r '.[]')
            fi

            if [ -z "${TESTS}" ]; then
              echo "No tests found for suite: ${SUITE}"
              exit 1
            fi

            echo "Tests:"
            echo "${TESTS}" | sed 's/^/ - /'

            # Write test list for traceability
            echo "${TESTS}" > "${OUTDIR}/tests.txt"

            # Sequential execution: submit child workflows via argo CLI is one approach,
            # but inside cluster we can call the Kubernetes API by creating Workflow objects.
            # Day-1: write a marker file; actual execution is delegated via an Argo "resource" template below.
            echo "READY" > "${OUTDIR}/suite_ready.txt"
      volumes:
        - name: nfs
          persistentVolumeClaim:
            claimName: {{ .Values.nfs.pvcName }}

    # Day-1 simplification: We’ll create child Workflows via resource template in the next iteration
    # For now, you’ll run `test-runner` manually or we’ll add fan-out in the next step.

Important: The above gets Argo installed + UI + core config + creates suite-runner, but I intentionally left the “child workflow fan-out” portion as a next edit because there are two clean approaches:
	•	generate a Workflow per test via resource templates (recommended)
	•	use Argo DAG withParam to call test-runner directly (also good)

I’ll include the test-runner now, and in the next message we can wire suite-runner → withParam properly. (No extra questions needed; I can pick the recommended approach by default.)

⸻

templates/workflowtemplate-test-runner.yaml

This is a functional placeholder that:
	•	mounts NFS
	•	clones Git at the same ref
	•	reads a test YAML path and “routes” to genai-perf / sft / pretrain (stubs for now)

apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata:
  name: test-runner
  namespace: {{ include "aifv.validationNamespace" . }}
spec:
  serviceAccountName: {{ include "aifv.saName" . }}
  ttlStrategy:
    secondsAfterCompletion: {{ .Values.workflow.ttlSecondsAfterFinished }}
  entrypoint: run-test
  arguments:
    parameters:
      - name: test_path
        value: "tests/perf/example.yaml"
      - name: git_ref
        value: "{{ .Values.git.defaultRef }}"
      - name: run_id
        value: ""
  templates:
    - name: run-test
      inputs:
        parameters:
          - name: test_path
          - name: git_ref
          - name: run_id
      container:
        image: "{{ .Values.workflow.image.repository }}:{{ .Values.workflow.image.tag }}"
        command: ["bash","-lc"]
        env:
          - name: GIT_REPO_URL
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-git
                key: repoUrl
          - name: NFS_RESULTS
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-nfs
                key: resultsPath
          - name: NFS_DATASETS
            valueFrom:
              configMapKeyRef:
                name: ai-factory-validation-nfs
                key: datasetsPath
        volumeMounts:
          - name: nfs
            mountPath: {{ .Values.nfs.mountPath }}
        args:
          - |
            set -euo pipefail
            apt-get update && apt-get install -y --no-install-recommends git ca-certificates jq && rm -rf /var/lib/apt/lists/*

            RUN_ID="{{`{{inputs.parameters.run_id}}`}}"
            if [ -z "${RUN_ID}" ]; then
              RUN_ID="run-$(date +%Y%m%d-%H%M%S)"
            fi

            REF="{{`{{inputs.parameters.git_ref}}`}}"
            TEST="{{`{{inputs.parameters.test_path}}`}}"

            echo "RunID: ${RUN_ID}"
            echo "Ref:   ${REF}"
            echo "Test:  ${TEST}"

            WORKDIR="$(mktemp -d)"
            cd "${WORKDIR}"
            git clone "${GIT_REPO_URL}" repo
            cd repo
            git checkout "${REF}"

            if [ ! -f "${TEST}" ]; then
              echo "Test file not found: ${TEST}"
              exit 1
            fi

            OUTDIR="${NFS_RESULTS}/${RUN_ID}/$(basename "${TEST}" .yaml)"
            mkdir -p "${OUTDIR}"

            cp "${TEST}" "${OUTDIR}/test.yaml"
            echo "${REF}" > "${OUTDIR}/git_ref.txt"

            # Day-1 routing: expect test yaml contains a minimal JSON-ish contract later.
            # For now, just create a placeholder result.
            echo "{\"status\":\"TODO\",\"test\":\"${TEST}\",\"ref\":\"${REF}\"}" > "${OUTDIR}/result.json"

            echo "Wrote ${OUTDIR}/result.json"
      volumes:
        - name: nfs
          persistentVolumeClaim:
            claimName: {{ .Values.nfs.pvcName }}


⸻

templates/ingress-argo-server.yaml

This assumes the argo-workflows chart creates a Service in the argo namespace. The service name is typically argo-workflows-server (varies by chart). You may need to adjust after your first install (kubectl -n argo get svc).

{{- if .Values.ingress.enabled }}
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: argo-server
  namespace: {{ include "aifv.argoNamespace" . }}
spec:
  ingressClassName: {{ .Values.ingress.className }}
  rules:
    - host: {{ .Values.ingress.host }}
      http:
        paths:
          - path: {{ .Values.ingress.path }}
            pathType: Prefix
            backend:
              service:
                name: argo-workflows-server
                port:
                  number: 2746
{{- end }}


⸻

4) Install + validate

Install

helm dependency update ./ai-factory-validation-bootstrap

helm upgrade --install ai-factory-validation ./ai-factory-validation-bootstrap \
  -n argo --create-namespace \
  -f values.yaml

Verify Argo + templates

kubectl -n argo get pods
kubectl -n validation get workflowtemplates

Access UI
	•	If ingress enabled: open host
	•	Or port-forward:

kubectl -n argo port-forward svc/argo-workflows-server 2746:2746


⸻

5) Next step: wire suite-runner to actually fan out tests

Right now suite-runner discovers tests and writes them to NFS, and test-runner can run a single test.

Next (what I suggest we implement immediately):
	•	In suite-runner, add a Python step that outputs a JSON array of test paths
	•	Then use Argo withParam to call test-runner for each test:
	•	sequential or parallel (honor .Values.workflow.defaultParallelism)

That gives you your full “UI → submit suite → it fans out” experience.

⸻

If you’re good with this direction

In the next message, I’ll paste the upgraded suite-runner template that:
	•	parses suite folder OR suite JSON file
	•	produces tests.json
	•	fans out into test-runner with withParam
	•	writes a summary.json at the end

…and then we’ll start filling test-runner execution blocks for:
	•	genai-perf (Job template)
	•	SFT (PyTorchJob or JobSet or plain Job)
	•	pretraining smoke (same)

No extra dependencies needed.



They fit in two places, and you’ll be happiest if you separate them by intent:
	1.	Bootstrap manifests (cluster add-ons) → go inside the Helm chart (ai-factory-validation-bootstrap)
	2.	Workload manifests (the actual validation test workloads) → go in the Git test-catalog repo (pulled by workflows), with optional overlays on NFS.

That split keeps “one-click install” clean, and keeps “test definitions” versioned and portable.

⸻

1) What goes into the Helm chart vs Git vs NFS

A) Put inside the Helm chart (bootstrap layer)

These are the things you want installed once per cluster:
	•	Argo Workflows install (dependency)
	•	validation namespace + SA + RBAC
	•	ConfigMaps (git url/ref, nfs pvc + paths)
	•	WorkflowTemplates (suite-runner, test-runner)
	•	Optional Ingress for Argo UI

✅ These are stable, cluster-scoped-ish, and don’t change per test case.

⸻

B) Put inside Git (test catalog layer) — this is where your “set of manifests” usually belongs

Your existing manifests that run:
	•	inference servers (vLLM/TGI/Triton/TRT-LLM)
	•	genai-perf Jobs
	•	SFT/pretrain Jobs / PyTorchJobs / JobSets
	•	services, HPA, configmaps per test
	•	tolerations/node selectors/runtimeClass, etc.

→ Place them under the Git repo that Argo clones.

Suggested structure

ai-factory-validation/
  manifests/
    inference/
      vllm/
        base/                 # deployment+svc+cm generic
        overlays/
          h100-8x/            # nodeSelector/tolerations/resources
          h200-8x/
      triton/
    perf/
      genai-perf/
        base/
        overlays/
          ttft/
          throughput/
    training/
      sft/
        base/
        overlays/
          lora/
          full-finetune/
      pretrain-smoke/
  tests/
    inference/
      vllm_llama3_70b_h100_8x.yaml      # points to manifests + params
    perf/
      genai_perf_ttft.yaml
    training/
      sft_lora_smoke.yaml
  suites/
    smoke/                               # folder of test yamls
    full/

Why Git is best here
	•	versioned + reviewable
	•	tied to a commit SHA (provenance)
	•	easy to share across clusters

⸻

C) Put on NFS (data + results + optional local overrides)

NFS is perfect for:
	•	datasets / prompts / checkpoints
	•	outputs (results JSON, logs, summaries)
	•	optional “override manifests” for quick local testing

Recommended:

/mnt/nfs/datasets/...
/mnt/nfs/checkpoints/...
/mnt/nfs/prompts/...
/mnt/nfs/results/<run-id>/...
/mnt/nfs/overrides/   # optional: emergency hotfix manifests without git


⸻

2) How your manifests are “used” by the workflows

Pattern 1 (recommended): Treat manifests as Kustomize/Helm units

Instead of raw kubectl apply -f, wrap them as:
	•	Kustomize bases + overlays (super good for GPU configs)
or
	•	Helm charts with values per test

Then each test case YAML simply points to what to deploy.

Example test case (Git tests/perf/genai_perf_ttft.yaml):

id: genai-perf-ttft
kind: perf
deploy:
  kustomize: manifests/inference/vllm/overlays/h100-8x
run:
  kustomize: manifests/perf/genai-perf/overlays/ttft
collect:
  results:
    - path: /output/results.json
thresholds:
  p95_ms: 450

Pattern 2: Raw manifests

If they’re already “done” as plain YAML folders, you can still do:
	•	kubectl apply -f manifests/inference/vllm/h100-8x/
	•	kubectl apply -f manifests/perf/genai-perf/ttft/

But you’ll quickly want overlays as matrix grows.

⸻

3) Where exactly to put “my set of manifests” right now

If you already have a working set of YAMLs, do this:

Step A: Move them into the Git repo under manifests/

Group by function:
	•	manifests/inference/...
	•	manifests/perf/...
	•	manifests/training/...

Step B: Create “test case YAMLs” that reference them

In tests/..., one per scenario, each pointing to a manifest folder and parameters.

Step C: Suite = folder of tests

suites/smoke/ contains test yamls. suite-runner will iterate them.

⸻

4) How this plugs into Argo UI “Submit”
	•	You submit suite-runner
	•	Provide suite_path = suites/full (or suites/smoke)
	•	It clones Git and applies the manifests referenced by each test

⸻

5) Practical recommendation (so you don’t redo work)

Don’t rewrite your manifests. Just reorganize them:
	•	Put your existing YAML folders under manifests/
	•	Add thin Kustomize overlays later only where needed (nodeSelector/resources)

⸻

Next step (no questions needed)

If you paste the top-level list of your manifest folders (even just names), I’ll map them into the exact Git structure above and show:
	•	how each becomes a test.yaml
	•	how test-runner should apply them (kubectl vs kustomize/helm)
	•	how results/log collection should be standardized on NFS