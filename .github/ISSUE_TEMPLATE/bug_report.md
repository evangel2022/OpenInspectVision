name: Bug report
description: Something in OpenInspect Vision does not work as documented
labels: ["bug"]
body:
  - type: markdown
    attributes:
      value: |
        Thanks for the report. Please include the build identity from the Overview
        page and the diagnostics output — it makes most problems reproducible
        immediately.

  - type: input
    id: version
    attributes:
      label: Version / build
      description: "Overview page → Runtime & offline posture (Build, Phase, Commit, ONNX Runtime)"
      placeholder: "0.1.0 · Phase 4 · abc1234 · 1.32.0"
    validations:
      required: true

  - type: dropdown
    id: area
    attributes:
      label: Area
      options:
        - Live Vision (import / stream)
        - Vision engine (inference, model loading)
        - Inspection (tasks, runs)
        - Events (register, disposition)
        - Reports / export
        - Models & Devices (registry, backup)
        - Service startup / shutdown
        - Installation / dependencies
        - Documentation
        - Other
    validations:
      required: true

  - type: textarea
    id: what-happened
    attributes:
      label: What happened
      description: Also tell us what you expected to happen instead.
    validations:
      required: true

  - type: textarea
    id: steps
    attributes:
      label: Steps to reproduce
      placeholder: |
        1. Start with .\scripts\start.ps1
        2. Import assets/vision/samples_synthetic/demo-scene-wide.png
        3. Press "Start processing"
        4. ...
    validations:
      required: true

  - type: textarea
    id: diagnostics
    attributes:
      label: Diagnostics output
      description: |
        Paste the result of `GET http://127.0.0.1:8000/api/v1/system/diagnostics`
        (or the System health panel text).
      render: json

  - type: textarea
    id: logs
    attributes:
      label: Relevant log lines
      description: |
        From `backend/data/logs/openinspect.log`. Lines are structured
        (`timestamp LEVEL module message key=value`), so please keep the
        `task_id` / `run_id` / `error_code` fields.
      render: text

  - type: input
    id: environment
    attributes:
      label: Environment
      placeholder: "Windows 11 · Python 3.12.13 · Node 20 · CPU: Intel i5-14600KF · RAM 32 GB"

  - type: checkboxes
    id: confirmations
    attributes:
      label: Please confirm
      options:
        - label: I checked that no database file, `.env` or model weight is included in this report.
          required: true
        - label: This is not a security vulnerability (those go to the address in SECURITY-style private reporting).
          required: false
