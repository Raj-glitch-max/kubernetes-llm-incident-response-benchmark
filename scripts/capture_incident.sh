#!/bin/bash
# capture_incident.sh
# Collects evidence for the LLM pipeline post-chaos.

INCIDENT_ID=$1
CHAOS_TYPE=$2
GROUND_TRUTH=$3

if [ -z "$INCIDENT_ID" ] || [ -z "$CHAOS_TYPE" ] || [ -z "$GROUND_TRUTH" ]; then
    echo "Usage: ./capture_incident.sh <INC-XXX> <ChaosType> <GroundTruthCategory>"
    echo "Example: ./capture_incident.sh INC-001 pod_kill_random PodCrashLooping"
    exit 1
fi

# Incidents live in data/incidents/ — data/raw_logs/ is a pre-restructure path that
# no longer exists and is not what the eval side reads.
OUT_DIR="data/incidents/${INCIDENT_ID}"
mkdir -p "$OUT_DIR"

echo "📸 Capturing incident evidence into ${OUT_DIR}..."

# 1. Metadata (Setting Ground Truth BEFORE LLM is called)
cat <<EOF > "${OUT_DIR}/metadata.json"
{
  "incident_id": "${INCIDENT_ID}",
  "timestamp": "$(date -u +"%Y-%m-%dT%H:%M:%SZ")",
  "chaos_type": "${CHAOS_TYPE}",
  "ground_truth_category": "${GROUND_TRUTH}"
}
EOF

# 2. Target pod selection — prefer a pod that is actually unhealthy (non-Running phase,
#    a container reporting not-ready, or a CrashLoopBackOff/ImagePullBackOff waiting reason)
#    over the newest pod by startTime. "Newest" alone reliably selects a fresh, healthy
#    replacement for pod_kill-style chaos, since the killed pod is often already
#    garbage-collected by the time capture runs — this was silently producing clean,
#    healthy telemetry for supposedly-failing incidents (verified: all 16 legacy incidents
#    in data/incidents/ have Restart Count: 0 and zero fault-matching pod_logs content).
#    Falls back to highest restart count, then newest, if every pod looks healthy.
TARGET_POD=$(kubectl get pods -n default -l app=target-app -o json | python3 -c "
import json, sys

def restart_count(p):
    return sum(cs.get('restartCount', 0) for cs in p.get('status', {}).get('containerStatuses', []))

def is_unhealthy(p):
    status = p.get('status', {})
    if status.get('phase') != 'Running':
        return True
    for cs in status.get('containerStatuses', []):
        if not cs.get('ready', True):
            return True
        waiting = cs.get('state', {}).get('waiting', {})
        if waiting.get('reason') in ('CrashLoopBackOff', 'ImagePullBackOff', 'ErrImagePull'):
            return True
    return False

pods = json.load(sys.stdin).get('items', [])
if not pods:
    sys.exit(1)

candidates = [p for p in pods if is_unhealthy(p)] or pods
candidates.sort(key=restart_count, reverse=True)
print(candidates[0]['metadata']['name'])
")

if [ -z "$TARGET_POD" ]; then
    echo "⚠️  No pod found matching label app=target-app in namespace default."
    TARGET_POD="unknown"
fi

# 3. Events — scoped to the target pod via field-selector, NOT a namespace-wide dump.
#    `kubectl get events -n default` alone returns the whole namespace's rolling event
#    window (node bootstrap events, unrelated deploys, prior chaos runs still inside the
#    TTL) with no incident boundary — verified to cross-contaminate: e.g. a stale
#    ImagePullBackOff from an unrelated earlier run showed up in incidents labeled
#    oom_kill and network_partition that have no image-pull chaos at all.
kubectl get events -n default --field-selector involvedObject.name="$TARGET_POD" \
    --sort-by=.lastTimestamp > "${OUT_DIR}/events.txt"

# 4. Pod logs — for a container that has already restarted, plain `kubectl logs` returns
#    the *replacement* container's output, which is healthy startup noise. The evidence of
#    an OOMKill or a crash loop is in the terminated container's log, reachable only via
#    --previous. This is the same failure mode as the "newest pod" defect above, one level
#    down, and without it a re-capture of oom_kill/crash_loop incidents would again produce
#    fault-free logs. Capture the previous container when one exists; keep current as well.
RESTARTS=$(kubectl get pod "$TARGET_POD" -n default \
    -o jsonpath='{range .status.containerStatuses[*]}{.restartCount}{"\n"}{end}' 2>/dev/null \
    | sort -rn | head -1)
RESTARTS=${RESTARTS:-0}

: > "${OUT_DIR}/pod_logs.txt"
if [ "$RESTARTS" -gt 0 ]; then
    echo "===== previous container instance (restartCount=${RESTARTS}) =====" \
        >> "${OUT_DIR}/pod_logs.txt"
    kubectl logs "$TARGET_POD" -n default --previous --tail=200 \
        >> "${OUT_DIR}/pod_logs.txt" 2>/dev/null \
        || echo "(previous container log unavailable)" >> "${OUT_DIR}/pod_logs.txt"
    echo "" >> "${OUT_DIR}/pod_logs.txt"
    echo "===== current container instance =====" >> "${OUT_DIR}/pod_logs.txt"
fi
kubectl logs "$TARGET_POD" -n default --tail=200 >> "${OUT_DIR}/pod_logs.txt" \
    || echo "Could not fetch logs" >> "${OUT_DIR}/pod_logs.txt"

# 5. Describe Output
kubectl describe pod "$TARGET_POD" -n default > "${OUT_DIR}/describe_output.txt"

echo "✅ Capture complete for ${INCIDENT_ID}! (target pod: ${TARGET_POD})"
