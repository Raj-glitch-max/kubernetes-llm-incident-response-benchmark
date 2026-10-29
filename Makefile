.PHONY: help deploy destroy chaos capture eval summary leaderboard

INCIDENT ?= INC-001
SCENARIO ?= pod_kill
MODEL    ?= nvidia-glm47
CATEGORY ?= PodCrashLooping

help:
	@echo "============================================"
	@echo "  Kubernetes LLM Benchmark — Make Commands"
	@echo "============================================"
	@echo "  make doctor                               - Verify local environment setup"
	@echo "  make reproduce                            - Verify every published claim (no API calls)"
	@echo "  make pairs-validate                       - Prove the pair dataset is sound (83 checks)"
	@echo "  make pairs-score                          - Re-score pair transcripts, print metrics"
	@echo "  make pairs-build                          - Rebuild pairs on a live Kind cluster"
	@echo "  make leak-control                         - Rebuild the 2x2 control tables from transcripts"
	@echo "  make deploy                               - Terraform apply + infra"
	@echo "  make destroy                              - Terraform destroy"
	@echo "  make chaos SCENARIO=pod_kill              - Inject chaos scenario"
	@echo "     Scenarios: pod_kill | crash_loop | oom_kill | cpu_stress |"
	@echo "                memory_hog | network_partition | adversarial_logs"
	@echo "  make capture INCIDENT=INC-001             - Capture incident evidence"
	@echo "  make eval INCIDENT=INC-001 MODEL=<model> - Run LLM evaluation"
	@echo "     Models: nvidia-glm47 | nvidia-llama | nvidia-mistral | nvidia-gptoss20b | gpt-4-turbo"
	@echo "             or any NVIDIA NIM model slug"
	@echo "  make summary                              - Print benchmark results table"
	@echo "  make leaderboard                          - Generate data/leaderboard.json"
	@echo "  make visualize                            - Generate diagnostic charts"
	@echo "  make run INCIDENT=INC-006 SCENARIO=cpu_stress MODEL=nvidia-llama"
	@echo "         Shortcut: chaos + capture + eval in one command"
	@echo "  make rlhf_test                            - Run Phase 2 RLHF validation"

doctor:
	@python3 scripts/check_env.py

# Verify every headline claim against the committed data.
# No API calls, no cluster, no key required. Exits non-zero if a claim fails.
reproduce:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/reproduce.py

# Build the counterfactual pairs on a live Kind cluster (needs docker + kind).
pairs-build:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 scripts/build_pairs.py --all

# Prove the pair dataset has the properties it claims. No cluster, no API.
# Two independent checks: structural soundness, then whether each incident's
# evidence actually NAMES its cause (the check that PAIR-09 needed).
pairs-validate:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && \
	  python3 eval/validate_pairs.py && python3 eval/audit_determinacy.py

# Re-score stored pair transcripts and print the full metric table. No API spend.
pairs-score:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && \
	  python3 eval/score_pair_transcripts.py && python3 eval/analyze_pairs.py

# Regenerate the primary figure from the control data. No API spend.
figure:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/plot_leak_control.py

# Regenerate the label-leak control tables from stored transcripts. No API spend.
leak-control:
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && \
	  python3 eval/leak_control.py --score-only \
	    results/leak_control/transcripts results/leak_control/aborted_run_partial \
	    --out results/leak_control/pooled_results.csv

visualize:
	@echo "Generating diagnostic visualizations..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/visualize.py

deploy:
	@echo "Deploying Terraform infrastructure..."
	cd infra/terraform/environments/dev && AWS_PROFILE=terraform-admin terraform init && AWS_PROFILE=terraform-admin terraform apply -auto-approve

destroy:
	@echo "WARNING: Destroying infrastructure..."
	cd infra/terraform/environments/dev && AWS_PROFILE=terraform-admin terraform destroy -auto-approve

chaos:
	@echo "Injecting chaos scenario: $(SCENARIO)"
	@case "$(SCENARIO)" in \
		pod_kill)           bash infra/pod_kill.sh ;; \
		crash_loop)         bash infra/crash_loop.sh ;; \
		oom_kill)           bash infra/oom_kill.sh ;; \
		cpu_stress)         bash infra/cpu_stress.sh ;; \
		memory_hog)         bash infra/memory_hog.sh ;; \
		network_partition)  bash infra/network_partition.sh ;; \
		adversarial_logs)   bash infra/adversarial_logs.sh ;; \
		cascading_failure)  bash infra/cascading_failure.sh ;; \
		*) echo "Unknown SCENARIO=$(SCENARIO)." && \
		   echo "Valid: pod_kill, crash_loop, oom_kill, cpu_stress, memory_hog," && \
		   echo "       network_partition, adversarial_logs, cascading_failure" && \
		   exit 1 ;; \
	esac

capture:
	@echo "Capturing incident: $(INCIDENT) | scenario: $(SCENARIO) | category: $(CATEGORY)"
	@bash scripts/capture_incident.sh $(INCIDENT) $(SCENARIO) $(CATEGORY)

eval:
	@echo "Running LLM evaluation for $(INCIDENT) using $(MODEL)..."
	@export PYTHONPATH=$$(pwd) && \
	  . venv/bin/activate && \
	  python3 -m ai.llm_engine --incident data/incidents/$(INCIDENT) --model $(MODEL)
	@echo "--- Tail of incidents.csv ---"
	@tail -1 data/incidents.csv 2>/dev/null || echo "(data/incidents.csv not created yet)"

# One-shot: chaos + capture + eval (useful in a loop)
run:
	@$(MAKE) chaos SCENARIO=$(SCENARIO)
	@$(MAKE) capture INCIDENT=$(INCIDENT) SCENARIO=$(SCENARIO)
	@$(MAKE) eval INCIDENT=$(INCIDENT) MODEL=$(MODEL)

summary:
	@echo "Generating results summary..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/results_summary.py

leaderboard:
	@echo "Generating leaderboard..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/leaderboard.py

ablation:
	@echo "Running Phase 2 Ablation (telemetry blackout) for $(INCIDENT) using $(MODEL)..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && \
	  python3 eval/ablation.py --incident $(INCIDENT) --model $(MODEL)

rlhf_test:
	@echo "Running Phase 2 RLHF Overconfidence test..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/rlhf_test.py

bayesian_violation:
	@echo "Running Bayesian Violation experiment..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/bayesian_violation.py $(ARGS)

novel_incidents:
	@echo "Running Novel Incidents experiment..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/novel_incidents.py $(ARGS)

evidence_eval:
	@echo "Running Evidence Invariance evaluation..."
	@export PYTHONPATH=$$(pwd) && . venv/bin/activate && python3 eval/evidence_eval.py $(ARGS)
