# Ordered backlog

- B01 Repository discovery and requirements baseline (requires None)
- B02 Reproducible Windows development workspace (requires B01)
- B03 Typed contracts and durable persistence (requires B02)
- B04 Identity and tenant isolation (requires B03)
- B05 Roles, approval authority and audit (requires B04)
- B06 Reliable cross-language jobs (requires B03, B04)
- B07 Workspace shell and interaction design (requires B04, B05)
- B08 Asset library and rights records (requires B05, B06, B07)
- B09 Private DTA onboarding and brand versions (requires B07, B08)
- B10 First end-to-end static design (requires B06, B08, B09)
- B11 Portable brand knowledge (requires B09)
- B12 Campaign planning and calendars (requires B09, B10)
- B13 Brief intake and production scope (requires B10, B12)
- B14 Research and claim verification (requires B11, B13)
- B15 Prompt registry and compiler (requires B09, B11, B14)
- B16 Provider registry and model routing (requires B06, B15)
- B17 Orchestration and concept exploration (requires B13, B14, B15, B16)
- B18 Platform-native copy and executive review (requires B14, B17)
- B19 Scene model and full manual editor (requires B10, B13)
- B20 Template system and adaptive layout (requires B09, B19)
- B21 Art generation and image editing (requires B16, B17, B19, B20)
- B22 Deterministic image and vector exports (requires B19, B20, B21)
- B23 Panoramic carousel studio (requires B20, B22)
- B24 Diagrams and infographics (requires B14, B19, B22)
- B25 Video storyboard, presenter and voice (requires B16, B17, B18, B21)
- B26 Timeline, motion and audiovisual rendering (requires B22, B25)
- B27 Presentations, documents and collateral (requires B22, B24)
- B28 Email, website and advertising assets (requires B18, B20, B22)
- B29 Native projects and design interchange (requires B11, B23, B24, B26, B27, B28)
- B30 Quality assurance and targeted refinement (requires B18, B22, B23)
- B31 Enterprise review and approval engine (requires B05, B10, B30)
- B32 Scheduler and distribution control (requires B12, B31)
- B33 Five channel adapters (requires B32)
- B34 Marketing intelligence and attribution (requires B12, B32)
- B35 Governed learning and experiments (requires B15, B30, B34)
- B36 DTA internal pilot (requires B29, B30, B31, B32, B33, B34, B35)
- B37 Commercial tenant lifecycle (requires B05, B07, B09)
- B38 Plans, seats and entitlements (requires B37)
- B39 Metering and spend control (requires B06, B16, B38)
- B40 Subscriptions, invoices and payment reconciliation (requires B38, B39)
- B41 Platform administration and support (requires B37, B39, B40)
- B42 Enterprise identity and data governance (requires B05, B11, B37)
- B43 Hybrid storage and private execution (requires B06, B08, B16, B42)
- B44 Developer APIs and external integrations (requires B31, B34, B38, B42)
- B45 Observability and service objectives (requires B06, B32, B39)
- B46 Quality, accessibility and capacity testing (requires B29, B30, B32, B34, B43, B44, B45)
- B47 Defensive review and release evidence (requires B42, B43, B44, B46)
- B48 Infrastructure, delivery and recovery (requires B43, B45, B47)
- B49 DTA production readiness and handover (requires B36, B39, B45, B46, B47, B48)
- B50 Commercial beta and general availability (requires B40, B41, B42, B43, B44, B46, B47, B48, B33, B35)
- B51 Final requirements audit and maintenance (requires B49, B50)

ID | Component | Owner | Prompt | Acceptance
---|---|---|---|---
FR01 | Identity and tenant isolation | Engineering | B04 | deny foreign scope
FR02 | Private DTA onboarding and brand versions | Engineering | B09 | validate import
FR03 | Brief intake and production scope | Engineering | B13 | save brief
FR04 | Orchestration and concept exploration | Engineering | B17 | compare concepts
FR05 | Prompt registry and compiler | Engineering | B15 | compile version
FR06 | Provider registry and model routing | Engineering | B16 | route provider
FR07 | Brief intake and production scope | Engineering | B13 | exercise nine modes
FR08 | First end-to-end static design | Engineering | B10 | reload layers
FR09 | Deterministic image and vector exports | Engineering | B22 | check dimensions
FR10 | Email, website and advertising assets | Engineering | B28 | open formats
FR11 | Deterministic image and vector exports | Engineering | B22 | inspect export
FR12 | Asset library and rights records | Engineering | B08 | enforce rights
FR13 | Roles, approval authority and audit | Engineering | B05 | enforce quorum
FR14 | Scheduler and distribution control | Engineering | B32 | verify destination
FR15 | Marketing intelligence and attribution | Engineering | B34 | reconcile metrics
FR16 | Quality assurance and targeted refinement | Engineering | B30 | detect defect
FR17 | Governed learning and experiments | Engineering | B35 | require consent
FR18 | Identity and tenant isolation | Engineering | B04 | reject revoked
FR19 | Plans, seats and entitlements | Engineering | B38 | enforce seats
D01 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 1, retain topic, answer and status
D02 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 2, retain topic, answer and status
D03 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 3, retain topic, answer and status
D04 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 4, retain topic, answer and status
D05 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 5, retain topic, answer and status
D06 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 6, retain topic, answer and status
D07 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 7, retain topic, answer and status
D08 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 8, retain topic, answer and status
D09 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 9, retain topic, answer and status
D10 | Campaign planning and calendars | Strategy lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 10, retain topic, answer and status
D11 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 11, retain topic, answer and status
D12 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 12, retain topic, answer and status
D13 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 13, retain topic, answer and status
D14 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 14, retain topic, answer and status
D15 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 15, retain topic, answer and status
D16 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 16, retain topic, answer and status
D17 | Platform-native copy and executive review | Editorial lead | B09 to B18 | test_inputs.Inputs.test_round_trip ID 17, retain topic, answer and status
D18 | Research and claim verification | Research lead | B09 to B14 | test_inputs.Inputs.test_round_trip ID 18, retain topic, answer and status
D19 | Research and claim verification | Research lead | B09 to B14 | test_inputs.Inputs.test_round_trip ID 19, retain topic, answer and status
D20 | Research and claim verification | Research lead | B09 to B14 | test_inputs.Inputs.test_round_trip ID 20, retain topic, answer and status
D21 | Campaign planning and calendars | Campaign lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 21, retain topic, answer and status
D22 | Campaign planning and calendars | Campaign lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 22, retain topic, answer and status
D23 | Campaign planning and calendars | Campaign lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 23, retain topic, answer and status
D24 | Campaign planning and calendars | Campaign lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 24, retain topic, answer and status
D25 | Campaign planning and calendars | Campaign lead | B09 to B12 | test_inputs.Inputs.test_round_trip ID 25, retain topic, answer and status
D26 | Enterprise review and approval engine | Review lead | B09 to B31 | test_inputs.Inputs.test_round_trip ID 26, retain topic, answer and status
D27 | Subscriptions, invoices and payment reconciliation | Finance | B09 to B40 | test_inputs.Inputs.test_round_trip ID 27, retain topic, answer and status
D28 | Roles, approval authority and audit | Workspace owner | B09 to B05 | test_inputs.Inputs.test_round_trip ID 28, retain topic, answer and status
D29 | Marketing intelligence and attribution | Analyst | B09 to B34 | test_inputs.Inputs.test_round_trip ID 29, retain topic, answer and status
D30 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 30, retain topic, answer and status
D31 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 31, retain topic, answer and status
D32 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 32, retain topic, answer and status
D33 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 33, retain topic, answer and status
D34 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 34, retain topic, answer and status
D35 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 35, retain topic, answer and status
D36 | Private DTA onboarding and brand versions | Brand owner | B09 to B09 | test_inputs.Inputs.test_round_trip ID 36, retain topic, answer and status
D37 | Asset library and rights records | Asset steward | B09 to B08 | test_inputs.Inputs.test_round_trip ID 37, retain topic, answer and status
D38 | First end-to-end static design | Designer | B09 to B10 | test_inputs.Inputs.test_round_trip ID 38, retain topic, answer and status
D39 | First end-to-end static design | Designer | B09 to B10 | test_inputs.Inputs.test_round_trip ID 39, retain topic, answer and status
D40 | First end-to-end static design | Designer | B09 to B10 | test_inputs.Inputs.test_round_trip ID 40, retain topic, answer and status
D41 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 41, retain topic, answer and status
D42 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 42, retain topic, answer and status
D43 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 43, retain topic, answer and status
D44 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 44, retain topic, answer and status
D45 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 45, retain topic, answer and status
D46 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 46, retain topic, answer and status
D47 | Panoramic carousel studio | Designer | B09 to B23 | test_inputs.Inputs.test_round_trip ID 47, retain topic, answer and status
D48 | Panoramic carousel studio | Designer | B09 to B23 | test_inputs.Inputs.test_round_trip ID 48, retain topic, answer and status
D49 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 49, retain topic, answer and status
D50 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 50, retain topic, answer and status
D51 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 51, retain topic, answer and status
D52 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 52, retain topic, answer and status
D53 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 53, retain topic, answer and status
D54 | Art generation and image editing | Art director | B09 to B21 | test_inputs.Inputs.test_round_trip ID 54, retain topic, answer and status
D55 | Video storyboard, presenter and voice | Motion lead | B09 to B25 | test_inputs.Inputs.test_round_trip ID 55, retain topic, answer and status
D56 | Video storyboard, presenter and voice | Motion lead | B09 to B25 | test_inputs.Inputs.test_round_trip ID 56, retain topic, answer and status
D57 | Video storyboard, presenter and voice | Motion lead | B09 to B25 | test_inputs.Inputs.test_round_trip ID 57, retain topic, answer and status
D58 | Video storyboard, presenter and voice | Motion lead | B09 to B25 | test_inputs.Inputs.test_round_trip ID 58, retain topic, answer and status
D59 | Video storyboard, presenter and voice | Motion lead | B09 to B25 | test_inputs.Inputs.test_round_trip ID 59, retain topic, answer and status
D60 | Timeline, motion and audiovisual rendering | Motion lead | B09 to B26 | test_inputs.Inputs.test_round_trip ID 60, retain topic, answer and status
D61 | Timeline, motion and audiovisual rendering | Motion lead | B09 to B26 | test_inputs.Inputs.test_round_trip ID 61, retain topic, answer and status
D62 | Timeline, motion and audiovisual rendering | Motion lead | B09 to B26 | test_inputs.Inputs.test_round_trip ID 62, retain topic, answer and status
D63 | Repository discovery and requirements baseline | Architect | B09 to B01 | test_inputs.Inputs.test_round_trip ID 63, retain topic, answer and status
D64 | Infrastructure, delivery and recovery | Operations | B09 to B48 | test_inputs.Inputs.test_round_trip ID 64, retain topic, answer and status
D65 | Provider registry and model routing | Platform | B09 to B16 | test_inputs.Inputs.test_round_trip ID 65, retain topic, answer and status
D66 | Scene model and full manual editor | Designer | B09 to B19 | test_inputs.Inputs.test_round_trip ID 66, retain topic, answer and status
D67 | Roles, approval authority and audit | Workspace owner | B09 to B05 | test_inputs.Inputs.test_round_trip ID 67, retain topic, answer and status
D68 | Brief intake and production scope | Producer | B09 to B13 | test_inputs.Inputs.test_round_trip ID 68, retain topic, answer and status
D69 | Email, website and advertising assets | Producer | B09 to B28 | test_inputs.Inputs.test_round_trip ID 69, retain topic, answer and status
D70 | Asset library and rights records | Asset steward | B09 to B08 | test_inputs.Inputs.test_round_trip ID 70, retain topic, answer and status
D71 | Identity and tenant isolation | Identity | B09 to B04 | test_inputs.Inputs.test_round_trip ID 71, retain topic, answer and status
D72 | Enterprise review and approval engine | Review lead | B09 to B31 | test_inputs.Inputs.test_round_trip ID 72, retain topic, answer and status
D73 | Scheduler and distribution control | Publisher | B09 to B32 | test_inputs.Inputs.test_round_trip ID 73, retain topic, answer and status
D74 | Marketing intelligence and attribution | Analyst | B09 to B34 | test_inputs.Inputs.test_round_trip ID 74, retain topic, answer and status
D75 | Deterministic image and vector exports | Renderer | B09 to B22 | test_inputs.Inputs.test_round_trip ID 75, retain topic, answer and status
D76 | Template system and adaptive layout | Design lead | B09 to B20 | test_inputs.Inputs.test_round_trip ID 76, retain topic, answer and status
D77 | Quality assurance and targeted refinement | Quality | B09 to B30 | test_inputs.Inputs.test_round_trip ID 77, retain topic, answer and status
D78 | Orchestration and concept exploration | Platform | B09 to B17 | test_inputs.Inputs.test_round_trip ID 78, retain topic, answer and status
D79 | Reproducible Windows development workspace | Platform | B09 to B02 | test_inputs.Inputs.test_round_trip ID 79, retain topic, answer and status
D80 | DTA production readiness and handover | Release lead | B09 to B49 | test_inputs.Inputs.test_round_trip ID 80, retain topic, answer and status
D81 | Plans, seats and entitlements | Finance | B09 to B38 | test_inputs.Inputs.test_round_trip ID 81, retain topic, answer and status
D82 | Defensive review and release evidence | Security | B09 to B47 | test_inputs.Inputs.test_round_trip ID 82, retain topic, answer and status
D83 | Prompt registry and compiler | Editorial lead | B09 to B15 | test_inputs.Inputs.test_round_trip ID 83, retain topic, answer and status
D84 | Repository discovery and requirements baseline | Architect | B09 to B01 | test_inputs.Inputs.test_round_trip ID 84, retain topic, answer and status
D85 | Brief intake and production scope | Producer | B09 to B13 | test_inputs.Inputs.test_round_trip ID 85, retain topic, answer and status
D86 | Orchestration and concept exploration | Creative lead | B09 to B17 | test_inputs.Inputs.test_round_trip ID 86, retain topic, answer and status
D87 | Provider registry and model routing | Platform | B09 to B16 | test_inputs.Inputs.test_round_trip ID 87, retain topic, answer and status
D88 | Quality assurance and targeted refinement | Quality | B09 to B30 | test_inputs.Inputs.test_round_trip ID 88, retain topic, answer and status
D89 | Quality assurance and targeted refinement | Quality | B09 to B30 | test_inputs.Inputs.test_round_trip ID 89, retain topic, answer and status
D90 | Quality assurance and targeted refinement | Quality | B09 to B30 | test_inputs.Inputs.test_round_trip ID 90, retain topic, answer and status
D91 | Quality assurance and targeted refinement | Quality | B09 to B30 | test_inputs.Inputs.test_round_trip ID 91, retain topic, answer and status
D92 | Governed learning and experiments | Analyst | B09 to B35 | test_inputs.Inputs.test_round_trip ID 92, retain topic, answer and status
D93 | Asset library and rights records | Asset steward | B09 to B08 | test_inputs.Inputs.test_round_trip ID 93, retain topic, answer and status
D94 | Five channel adapters | Publisher | B09 to B33 | test_inputs.Inputs.test_round_trip ID 94, retain topic, answer and status
