# Demo evidence

Generated 2026-12-19T06:01:35.720743+00:00 · backend **offline-stub**

## 1. v2 active, investigate A003 (new device, gift-card merchant, 900)
active version: **v2**
final **decline** · rule `MODEL_RECOMMENDATION` · model Claude Sonnet 5.5 · version v2 · latency 0.01s · tool calls 5 · attempts [('Claude Sonnet 5.5', 'ok')]

## 2. LIVE ROLLBACK v2 to v1, same alert, no restart
rolled back from **v2** to **v1**
final **escalate** · rule `R1_CONFIDENCE` · model Claude Sonnet 5.5 · version v1 · latency 0.00s · tool calls 4 · attempts [('Claude Sonnet 5.5', 'ok')]
Behaviour changed: v1 has no device tool, so the device age is unknown and the agent escalates.

## 3. Restored v2, same alert
active version: **v2**
final **decline** · rule `MODEL_RECOMMENDATION` · model Claude Sonnet 5.5 · version v2 · latency 0.00s · tool calls 5 · attempts [('Claude Sonnet 5.5', 'ok')]

## 4. FALLBACK: model outage on both models (A012, low-risk coffee)
Simulated outage on every model. The rules-based triage runs with no tools.
final **approve** · rule `FALLBACK_LOW_RISK_NO_RULES` · model none (rules fallback) · version v2 · latency 0.00s · tool calls 0 · attempts [('Claude Sonnet 5.5', 'error'), ('Claude Haiku 5.5', 'error')]
labelled fallback: True

## 5. FALLBACK path for tools: live merchant-risk tool fails (A012)
tool failures recorded: ['get_merchant_risk']
final **escalate** · rule `R2_TOOL_FAILURE` · model Claude Sonnet 5.5 · version v2 · latency 0.61s · tool calls 5 · attempts [('Claude Sonnet 5.5', 'ok')]
The copilot escalates rather than guessing a merchant risk.

## 6. MODEL FAILOVER: Sonnet 5.5 is down, Haiku 5.5 answers (A012)
Primary = Sonnet 5.5, simulated outage on Sonnet only.
final **approve** · rule `MODEL_RECOMMENDATION` · model Claude Haiku 5.5 · version v2 · latency 0.00s · tool calls 5 · attempts [('Claude Sonnet 5.5', 'error'), ('Claude Haiku 5.5', 'ok')]

## 7. ROUTER: policy picks the model per alert (dropdown set to the other model)
A001 (low risk, 42.10): risk tier low, amount 42.1 -> light model -> Claude Haiku 5.5
A003 (high risk, 900): risk tier high -> strong model -> Claude Sonnet 5.5

Active version restored to **v2** at the end of the demo.
