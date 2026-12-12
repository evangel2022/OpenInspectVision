name: Feature request
description: Suggest a capability for OpenInspect Vision
labels: ["enhancement"]
body:
  - type: markdown
    attributes:
      value: |
        Please keep the project's constraints in mind: local execution,
        offline-first, CPU-first, no cloud, and **no fabricated demo data**.
        See ROADMAP.md for what is explicitly out of scope for 0.1.x.

  - type: textarea
    id: problem
    attributes:
      label: The problem
      description: What can't you do today, and in what real situation?
    validations:
      required: true

  - type: textarea
    id: proposal
    attributes:
      label: Proposed solution
    validations:
      required: true

  - type: dropdown
    id: area
    attributes:
      label: Area
      options:
        - Vision engine / models
        - Live Vision UI
        - Inspection workflow
        - Events / reporting
        - Persistence / backup
        - Operations / deployment
        - Documentation
        - Other
    validations:
      required: true

  - type: textarea
    id: licensing
    attributes:
      label: Licensing impact
      description: |
        If this needs a new dependency or model, does it allow redistribution and
        commercial use? (AGPL/GPL code cannot go on the default runtime path —
        see docs/GPL_BOUNDARY.md.)

  - type: textarea
    id: alternatives
    attributes:
      label: Alternatives considered

  - type: checkboxes
    id: confirms
    attributes:
      label: Please confirm
      options:
        - label: This does not require simulated data to be presented as a real measurement.
          required: true
        - label: This does not require cloud services or telemetry.
          required: true
