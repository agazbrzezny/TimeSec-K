#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for suite in test_aamas_demo.py test_kp_visual_designer.py test_kp_timed_lab_api.py test_kp_timed_evidence.py test_kp_translation_certificate.py test_scenario_provenance.py test_host_header.py test_request_validation.py test_static_fonts.py; do
  python3 -m unittest discover -s tests -p "$suite" -v
done
