.PHONY: help doctor test reproduce pairs-build pairs-validate pairs-score leak-control figure chaos capture eval run

INCIDENT ?= INC-001
SCENARIO ?= pod_kill
MODEL    ?= nvidia-llama
CATEGORY ?= PodCrashLooping

help:
	@echo "============================================"
	@echo "  Kubernetes LLM Benchmark — Make Commands"
	@echo "============================================"
	@echo "  make doctor             - Verify local environment setup"
	@echo "  make test               - Run unit and regression tests"
	@echo "  make reproduce          - Verify published claims offline (no API calls)"
	@echo "  make pairs-validate     - Run pair structural & determinacy checks"
	@echo "  make pairs-score        - Re-score pair transcripts and print metrics"
	@echo "  make pairs-build        - Rebuild pairs on a live Kind cluster"
	@echo "  make leak-control       - Re-score 2x2 leak-control transcripts"
	@echo "  make figure             - Regenerate figures/leak_control.png & pair_flip_rate.png"
	@echo "  make chaos SCENARIO=... - Inject chaos scenario into cluster"
	@echo "  make capture INCIDENT=... SCENARIO=... CATEGORY=... - Capture telemetry"
	@echo "  make eval INCIDENT=... MODEL=... - Run LLM evaluation"
	@echo "  make run INCIDENT=... SCENARIO=... CATEGORY=... MODEL=... - chaos + capture + eval"

doctor:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && python3 scripts/check_env.py

test:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && pytest eval/test_evaluate.py -v

reproduce:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && python3 eval/reproduce.py

pairs-build:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && python3 scripts/build_pairs.py --all

pairs-validate:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && \
	  python3 eval/validate_pairs.py && python3 eval/audit_determinacy.py

pairs-score:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && \
	  python3 eval/score_pair_transcripts.py && python3 eval/analyze_pairs.py

figure:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && \
	  python3 eval/plot_leak_control.py && python3 eval/plot_pairs.py

leak-control:
	@PYTHONPATH=$$(pwd) . venv/bin/activate && \
	  python3 eval/leak_control.py --score-only results/leak_control/transcripts \
	    --out results/leak_control/leak_control_results.csv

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
	@PYTHONPATH=$$(pwd) . venv/bin/activate && \
	  python3 -m ai.llm_engine --incident data/incidents/$(INCIDENT) --model $(MODEL)

run:
	@$(MAKE) chaos SCENARIO=$(SCENARIO)
	@$(MAKE) capture INCIDENT=$(INCIDENT) SCENARIO=$(SCENARIO) CATEGORY=$(CATEGORY)
	@$(MAKE) eval INCIDENT=$(INCIDENT) MODEL=$(MODEL)
