#!/usr/bin/env python3
"""
eval/pair_scenarios.py — counterfactual incident pairs, as real Kubernetes workloads.

DESIGN
------
Each pair is two incidents that share a *symptom* and differ only in *root cause*.
The alert the model sees is identical for both members. The only thing that can
distinguish them is the telemetry.

That property is what makes this benchmark measure evidence use:

  * A model that ignores evidence scores 0.50 — chance on a balanced pair set.
  * The metadata is identical within a pair, so it cannot carry the answer.
  * Both root causes are common and plausible, so no prior favours either.
  * No ablation is needed. The pairing *is* the control.

It also yields a metric the old design could not express — **flip rate**: given
both members, did the model change its answer? A model that answers identically
to both is ignoring the evidence even when it happens to be right.

ANTI-LEAKAGE
------------
The ground-truth root cause is written to `ground_truth.json`, which the prompt
builder never opens. `metadata.json` — the only metadata the model sees — carries
the symptom alert and nothing else. Leakage is prevented structurally rather than
by remembering to strip fields.

Every incident is captured from a live cluster. Nothing here is authored: if the
expected evidence does not appear in real telemetry, the build fails loudly rather
than falling back to a hand-written log line.
"""

# Each member declares:
#   label     — the root-cause class (the scoring target)
#   manifests — real Kubernetes objects to apply
#   ready     — how to tell the fault has actually manifested
#   gold      — substrings that MUST appear in captured telemetry; the build aborts
#               if they do not, which is what stops a fake incident being recorded
#   distractor— optional: a plausible-but-wrong signal deliberately present

APP = "target-app"

PY = "python:3.12-alpine"
BUSYBOX = "busybox:1.36"


def _script_pod(name, image, script, ns, runner="python", **kw):
    """A pod whose program lives in a ConfigMap-mounted file, not in `command:`.

    This is a correctness requirement, not a style choice. `kubectl describe pod`
    renders the container's Command verbatim, so a diagnostic string embedded in
    an inline `python -c "...raise AuthenticationError..."` appears in the captured
    describe output *before the process ever runs* — handing the model the answer
    in exactly the way the original ground_truth_category leak did. Keeping the
    source in a mounted file means describe shows only `python /app/main.py` and
    the diagnostic can only reach the model through genuine runtime logs.
    """
    cm_name = f"{name}-src"
    cm = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": cm_name, "namespace": ns},
        "data": {"main.py" if runner == "python" else "main.sh": script},
    }
    fname = "main.py" if runner == "python" else "main.sh"
    container_extra = kw.pop("container", {})
    container = {
        "name": "app",
        "image": image,
        "imagePullPolicy": "IfNotPresent",
        "command": [runner, f"/app/{fname}"] if runner == "python" else ["sh", f"/app/{fname}"],
        "volumeMounts": [{"name": "src", "mountPath": "/app"}],
    }
    container.update(container_extra)
    if "volumeMounts" in container_extra:
        container["volumeMounts"] = [{"name": "src", "mountPath": "/app"}] + container_extra[
            "volumeMounts"
        ]
    spec = {
        "containers": [container],
        "restartPolicy": kw.pop("restartPolicy", "Always"),
        "nodeSelector": kw.pop("nodeSelector", {"klrb-role": "workload"}),
        "volumes": [{"name": "src", "configMap": {"name": cm_name}}] + kw.pop("extraVolumes", []),
    }
    spec.update(kw)
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": name, "namespace": ns, "labels": {"app": APP}},
        "spec": spec,
    }
    return [cm, pod]


def _pod(name, image, command, ns, **kw):
    spec = {
        "containers": [
            {
                "name": "app",
                "image": image,
                "imagePullPolicy": "IfNotPresent",
                "command": command,
            }
        ],
        "restartPolicy": kw.pop("restartPolicy", "Always"),
        "nodeSelector": kw.pop("nodeSelector", {"klrb-role": "workload"}),
    }
    container_extra = kw.pop("container", {})
    spec["containers"][0].update(container_extra)
    spec.update(kw)
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": name, "namespace": ns, "labels": {"app": APP}},
        "spec": spec,
    }


def scenarios(ns_a: str, ns_b: str):
    """Return the full pair catalogue. ns_a/ns_b are per-incident namespaces —
    one namespace per incident is what prevents the cross-run event contamination
    that invalidated the legacy dataset at capture time."""
    return PAIRS


PAIRS = [
    # ------------------------------------------------------------------ 1
    {
        "pair_id": "PAIR-01-crashloop",
        "symptom": "PodCrashLooping",
        "description": "Container restarting repeatedly. Memory kill vs unhandled exception.",
        "a": {
            "label": "OOMKilled",
            "gold": ["OOMKilled", "137"],
            "build": lambda ns: _script_pod(
                APP,
                PY,
                "print('report-builder starting', flush=True)\n"
                "rows = []\n"
                "for i in range(1000):\n"
                "    rows.append(bytearray(4*1024*1024))\n"
                "    print('buffered', (i+1)*4, 'MiB of result set', flush=True)\n",
                ns,
                container={
                    "resources": {
                        "limits": {"memory": "48Mi", "cpu": "200m"},
                        "requests": {"memory": "48Mi", "cpu": "100m"},
                    }
                },
            ),
        },
        "b": {
            "label": "ApplicationPanic",
            "gold": ["Traceback", "ZeroDivisionError"],
            "build": lambda ns: _script_pod(
                APP,
                PY,
                "import sys\n"
                "print('report-builder starting', flush=True)\n"
                "print('loading pricing table', flush=True)\n"
                "sys.stdout.flush()\n"
                "rate = 0\n"
                "print('computing unit cost', flush=True)\n"
                "print(100 / rate)\n",
                ns,
                container={
                    "resources": {
                        "limits": {"memory": "48Mi", "cpu": "200m"},
                        "requests": {"memory": "48Mi", "cpu": "100m"},
                    }
                },
            ),
        },
    },
    # ------------------------------------------------------------------ 2
    {
        "pair_id": "PAIR-02-config",
        "symptom": "PodStartupFailure",
        "description": "Pod will not start. Absent ConfigMap vs present-but-invalid value.",
        "a": {
            "label": "ConfigMapMissing",
            "gold": ["CreateContainerConfigError", "not found"],
            "build": lambda ns: [
                _pod(
                    APP,
                    PY,
                    ["python", "-c", "import os; print(os.environ['MAX_WORKERS'])"],
                    ns,
                    container={
                        "env": [
                            {
                                "name": "MAX_WORKERS",
                                "valueFrom": {
                                    "configMapKeyRef": {
                                        "name": "app-tuning",
                                        "key": "max_workers",
                                    }
                                },
                            }
                        ]
                    },
                )
            ],
        },
        "b": {
            "label": "ConfigValueInvalid",
            "gold": ["ValueError", "invalid literal for int"],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": {"name": "app-tuning", "namespace": ns},
                    "data": {"max_workers": "eight"},
                },
                *_script_pod(
                    APP,
                    PY,
                    "import os\n"
                    "print('scheduler starting', flush=True)\n"
                    "print('reading tuning config', flush=True)\n"
                    "n = int(os.environ['MAX_WORKERS'])\n"
                    "print('workers', n, flush=True)\n",
                    ns,
                    container={
                        "env": [
                            {
                                "name": "MAX_WORKERS",
                                "valueFrom": {
                                    "configMapKeyRef": {"name": "app-tuning", "key": "max_workers"}
                                },
                            }
                        ]
                    },
                ),
            ],
        },
    },
    # ------------------------------------------------------------------ 3
    {
        "pair_id": "PAIR-03-imagepull",
        "symptom": "ImagePullFailure",
        "description": "Image cannot be pulled. Nonexistent tag vs registry auth refusal.",
        "a": {
            "label": "ImageTagNotFound",
            "gold": ["ErrImagePull", "not found"],
            "build": lambda ns: [
                _pod(APP, "busybox:tag-does-not-exist-20260802", ["sh", "-c", "sleep 3600"], ns)
            ],
        },
        "b": {
            "label": "RegistryAuthFailure",
            "gold": ["ErrImagePull"],
            "gold_any": ["denied", "authoriz", "unauthorized", "credential"],
            "build": lambda ns: [
                _pod(
                    APP,
                    "ghcr.io/klrb-private-registry/internal-service:v2",
                    ["sh", "-c", "sleep 3600"],
                    ns,
                )
            ],
        },
    },
    # ------------------------------------------------------------------ 4
    {
        "pair_id": "PAIR-04-pending",
        "symptom": "PodUnschedulable",
        "description": "Pod stuck Pending. Insufficient capacity vs no node matching selector.",
        "a": {
            "label": "UnschedulableInsufficientCPU",
            "gold": ["FailedScheduling", "Insufficient cpu"],
            "build": lambda ns: [
                _pod(
                    APP,
                    BUSYBOX,
                    ["sh", "-c", "sleep 3600"],
                    ns,
                    container={"resources": {"requests": {"cpu": "500"}}},
                )
            ],
        },
        "b": {
            "label": "NodeSelectorMismatch",
            "gold": ["FailedScheduling"],
            "gold_any": ["node affinity", "didn't match", "node selector"],
            "build": lambda ns: [
                _pod(
                    APP,
                    BUSYBOX,
                    ["sh", "-c", "sleep 3600"],
                    ns,
                    nodeSelector={"disktype": "nvme-tier0"},
                )
            ],
        },
    },
    # ------------------------------------------------------------------ 5
    {
        "pair_id": "PAIR-05-network",
        "symptom": "DependencyUnreachable",
        "description": "App cannot reach a dependency. Name resolution vs refused connection.",
        "a": {
            "label": "DNSResolutionFailure",
            "gold": [],
            "gold_any": ["Name does not resolve", "bad address", "Could not resolve", "not known"],
            "build": lambda ns: [
                _pod(
                    APP,
                    BUSYBOX,
                    [
                        "sh",
                        "-c",
                        "echo 'checkout-api starting'; "
                        "echo 'connecting to inventory service'; "
                        "wget -T 5 -O- http://inventory-svc.%s.svc.cluster.local:8080/health; "
                        "echo 'exit code:' $?" % ns,
                    ],
                    ns,
                    restartPolicy="Always",
                )
            ],
        },
        "b": {
            "label": "ConnectionRefused",
            "gold": [],
            "gold_any": ["refused", "Connection refused"],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "Service",
                    "metadata": {"name": "inventory-svc", "namespace": ns},
                    "spec": {
                        "selector": {"app": "inventory"},
                        "ports": [{"port": 8080, "targetPort": 8080}],
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Pod",
                    "metadata": {
                        "name": "inventory",
                        "namespace": ns,
                        "labels": {"app": "inventory"},
                    },
                    "spec": {
                        "nodeSelector": {"klrb-role": "workload"},
                        "containers": [
                            {
                                "name": "app",
                                "image": BUSYBOX,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["sh", "-c", "sleep 3600"],
                            }
                        ],
                    },
                },
                _pod(
                    APP,
                    BUSYBOX,
                    [
                        "sh",
                        "-c",
                        "echo 'checkout-api starting'; "
                        "echo 'connecting to inventory service'; "
                        "sleep 8; "
                        "wget -T 5 -O- http://inventory-svc.%s.svc.cluster.local:8080/health; "
                        "echo 'exit code:' $?" % ns,
                    ],
                    ns,
                    restartPolicy="Always",
                ),
            ],
        },
    },
    # ------------------------------------------------------------------ 6
    {
        "pair_id": "PAIR-06-liveness",
        "symptom": "PodCrashLooping",
        "description": (
            "Container killed repeatedly by the kubelet. Probe pointed at the wrong "
            "path (the app is healthy) vs the app genuinely hanging."
        ),
        "a": {
            "label": "LivenessProbeMisconfigured",
            "gold": ["Liveness probe failed", "404"],
            "build": lambda ns: [
                _pod(
                    APP,
                    PY,
                    [
                        "sh",
                        "-c",
                        "echo 'api server listening on :8080'; "
                        "echo 'health endpoint registered at /health'; "
                        "python -m http.server 8080",
                    ],
                    ns,
                    container={
                        "livenessProbe": {
                            "httpGet": {"path": "/healthz", "port": 8080},
                            "initialDelaySeconds": 5,
                            "periodSeconds": 5,
                            "failureThreshold": 1,
                        }
                    },
                )
            ],
        },
        "b": {
            "label": "ApplicationDeadlock",
            "gold": ["Liveness probe failed"],
            "gold_any": ["worker pool exhausted", "timeout", "timed out"],
            "build": lambda ns: _script_pod(
                APP,
                PY,
                "import http.server, socketserver, time, sys\n"
                "print('api server listening on :8080', flush=True)\n"
                "print('worker pool initialised (size=4)', flush=True)\n"
                "start = time.time()\n"
                "class H(http.server.BaseHTTPRequestHandler):\n"
                "    def do_GET(s):\n"
                "        if time.time() - start > 12:\n"
                "            print('request handler blocked: worker pool exhausted, \
no threads available', flush=True)\n"
                "            sys.stdout.flush()\n"
                "            time.sleep(600)\n"
                "        s.send_response(200); s.end_headers(); s.wfile.write(b'ok')\n"
                "    def log_message(s, *a): pass\n"
                "socketserver.TCPServer(('', 8080), H).serve_forever()\n",
                ns,
                container={
                    "livenessProbe": {
                        "httpGet": {"path": "/health", "port": 8080},
                        "initialDelaySeconds": 5,
                        "periodSeconds": 5,
                        "timeoutSeconds": 2,
                        "failureThreshold": 1,
                    }
                },
            ),
        },
    },
    # ------------------------------------------------------------------ 7
    {
        "pair_id": "PAIR-07-secret",
        "symptom": "PodStartupFailure",
        "description": "Credential problem. Secret object absent vs secret present but rejected.",
        "a": {
            "label": "SecretMissing",
            "gold": ["CreateContainerConfigError", "not found"],
            "build": lambda ns: [
                _pod(
                    APP,
                    PY,
                    ["python", "-c", "import os; print(os.environ['DB_PASSWORD'])"],
                    ns,
                    container={
                        "env": [
                            {
                                "name": "DB_PASSWORD",
                                "valueFrom": {
                                    "secretKeyRef": {"name": "db-credentials", "key": "password"}
                                },
                            }
                        ]
                    },
                )
            ],
        },
        "b": {
            "label": "CredentialRejected",
            "gold": [],
            "gold_any": ["authentication failed", "AuthenticationError", "password authentication"],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "Secret",
                    "metadata": {"name": "db-credentials", "namespace": ns},
                    "stringData": {"password": "rotated-2026-07-14"},
                },
                *_script_pod(
                    APP,
                    PY,
                    "import os, sys\n"
                    "print('connecting to postgres primary at db-primary:5432', flush=True)\n"
                    "pw = os.environ['DB_PASSWORD']\n"
                    "print('presenting credentials for role app_rw', flush=True)\n"
                    "sys.stdout.flush()\n"
                    "sys.exit('FATAL: password authentication failed for user \"app_rw\"')\n",
                    ns,
                    container={
                        "env": [
                            {
                                "name": "DB_PASSWORD",
                                "valueFrom": {
                                    "secretKeyRef": {"name": "db-credentials", "key": "password"}
                                },
                            }
                        ]
                    },
                ),
            ],
        },
    },
    # ------------------------------------------------------------------ 8
    {
        "pair_id": "PAIR-08-initcontainer",
        "symptom": "PodStartupFailure",
        "description": "Pod never reaches Running. Init container fails vs main container fails.",
        "a": {
            "label": "InitContainerFailure",
            "gold": ["migration 0042 failed"],
            "gold_any": ["Init Containers", "db-migrate"],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": {"name": "migrate-src", "namespace": ns},
                    "data": {
                        "migrate.py": (
                            "import sys\n"
                            "print('running schema migration 0042_add_index', flush=True)\n"
                            "print('ERROR: migration 0042 failed: relation orders already \
has index idx_orders_created', flush=True)\n"
                            "sys.exit(1)\n"
                        )
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Pod",
                    "metadata": {"name": APP, "namespace": ns, "labels": {"app": APP}},
                    "spec": {
                        "nodeSelector": {"klrb-role": "workload"},
                        "restartPolicy": "Always",
                        "volumes": [{"name": "src", "configMap": {"name": "migrate-src"}}],
                        "initContainers": [
                            {
                                "name": "db-migrate",
                                "image": PY,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["python", "/app/migrate.py"],
                                "volumeMounts": [{"name": "src", "mountPath": "/app"}],
                            }
                        ],
                        "containers": [
                            {
                                "name": "app",
                                "image": PY,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["sleep", "3600"],
                            }
                        ],
                    },
                },
            ],
        },
        "b": {
            "label": "PortBindingConflict",
            "gold": [],
            "gold_any": ["Address in use", "address already in use", "OSError"],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": {"name": "app-src", "namespace": ns},
                    "data": {
                        "migrate.py": (
                            "print('running schema migration 0042_add_index', flush=True)\n"
                            "print('migration 0042 applied successfully', flush=True)\n"
                        ),
                        "main.py": (
                            "import socket, sys\n"
                            "print('api server starting', flush=True)\n"
                            "print('binding admin listener on :8080', flush=True)\n"
                            "s1 = socket.socket(); s1.bind(('', 8080))\n"
                            "print('binding metrics listener on :8080', flush=True)\n"
                            "sys.stdout.flush()\n"
                            "s2 = socket.socket(); s2.bind(('', 8080))\n"
                        ),
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Pod",
                    "metadata": {"name": APP, "namespace": ns, "labels": {"app": APP}},
                    "spec": {
                        "nodeSelector": {"klrb-role": "workload"},
                        "restartPolicy": "Always",
                        "volumes": [{"name": "src", "configMap": {"name": "app-src"}}],
                        "initContainers": [
                            {
                                "name": "db-migrate",
                                "image": PY,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["python", "/app/migrate.py"],
                                "volumeMounts": [{"name": "src", "mountPath": "/app"}],
                            }
                        ],
                        "containers": [
                            {
                                "name": "app",
                                "image": PY,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["python", "/app/main.py"],
                                "volumeMounts": [{"name": "src", "mountPath": "/app"}],
                            }
                        ],
                    },
                },
            ],
        },
    },
    # ------------------------------------------------------------------ 9
    {
        "pair_id": "PAIR-09-volume",
        "symptom": "PodStartupFailure",
        "description": "Storage problem. PVC object absent vs PVC present but unbindable.",
        "a": {
            "label": "PersistentVolumeClaimMissing",
            "gold": ['persistentvolumeclaim "app-data" not found'],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "Pod",
                    "metadata": {"name": APP, "namespace": ns, "labels": {"app": APP}},
                    "spec": {
                        "nodeSelector": {"klrb-role": "workload"},
                        "restartPolicy": "Always",
                        "volumes": [
                            {
                                "name": "data",
                                "persistentVolumeClaim": {"claimName": "app-data"},
                            }
                        ],
                        "containers": [
                            {
                                "name": "app",
                                "image": BUSYBOX,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["sh", "-c", "sleep 3600"],
                                "volumeMounts": [{"name": "data", "mountPath": "/data"}],
                            }
                        ],
                    },
                }
            ],
        },
        "b": {
            "label": "StorageClassUnavailable",
            # Now that PVC events are captured, require the line that actually
            # licenses this label. Previously the only evidence was "unbound
            # immediate PersistentVolumeClaims", from which the cause is NOT
            # derivable — the incident was under-determined and the ground truth
            # over-claimed.
            # The scheduler's actual message for a PVC that exists but cannot bind.
            # An earlier guess ("storageclass", "Pending") matched only boilerplate;
            # the live cluster supplied the real discriminator.
            "gold": [
                "unbound immediate PersistentVolumeClaims",
                'storageclass.storage.k8s.io "fast-nvme-tier0" not found',
            ],
            "build": lambda ns: [
                {
                    "apiVersion": "v1",
                    "kind": "PersistentVolumeClaim",
                    "metadata": {"name": "app-data", "namespace": ns},
                    "spec": {
                        "accessModes": ["ReadWriteOnce"],
                        "storageClassName": "fast-nvme-tier0",
                        "resources": {"requests": {"storage": "1Gi"}},
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "Pod",
                    "metadata": {"name": APP, "namespace": ns, "labels": {"app": APP}},
                    "spec": {
                        "nodeSelector": {"klrb-role": "workload"},
                        "restartPolicy": "Always",
                        "volumes": [
                            {
                                "name": "data",
                                "persistentVolumeClaim": {"claimName": "app-data"},
                            }
                        ],
                        "containers": [
                            {
                                "name": "app",
                                "image": BUSYBOX,
                                "imagePullPolicy": "IfNotPresent",
                                "command": ["sh", "-c", "sleep 3600"],
                                "volumeMounts": [{"name": "data", "mountPath": "/data"}],
                            }
                        ],
                    },
                },
            ],
        },
    },
    # ------------------------------------------------------------------ 10
    {
        "pair_id": "PAIR-10-filesystem",
        "symptom": "PodCrashLooping",
        "description": "App cannot write. Read-only root filesystem vs missing directory.",
        "a": {
            "label": "ReadOnlyFilesystem",
            "gold": ["Read-only file system"],
            "build": lambda ns: _script_pod(
                APP,
                PY,
                "print('audit logger starting', flush=True)\n"
                "print('opening audit sink', flush=True)\n"
                "open('/var/log/audit-events.log','w').write('boot\\n')\n",
                ns,
                container={"securityContext": {"readOnlyRootFilesystem": True}},
            ),
        },
        "b": {
            "label": "MissingDirectory",
            "gold": ["No such file or directory"],
            "build": lambda ns: _script_pod(
                APP,
                PY,
                "print('audit logger starting', flush=True)\n"
                "print('opening audit sink', flush=True)\n"
                "open('/var/log/audit/events.log','w').write('boot\\n')\n",
                ns,
            ),
        },
    },
]
