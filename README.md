# Salesforce Release Governance POC

A production-grade Salesforce release and environment governance platform demonstrating automated release readiness validation, environment booking with contention resolution, multi-supplier accountability tracking, and runbook generation for complex multi-supplier Salesforce delivery programmes.

## What This Demonstrates

| Capability | Implementation |
|---|---|
| Release readiness governance | `release_governance/release_manager.py` — checklist enforcement, mandatory sign-offs (release manager, test lead, CAB), runbook validation before release gate |
| Environment booking & contention | `environment_manager/booking_manager.py` — priority-based booking calendar, contention logging, refresh scheduling, maintenance windows |
| Supplier/SI accountability | `supplier_tracker/supplier_accountability.py` — incident logging, delivery standard scoring (COMPLIANT/AT_RISK/NON_COMPLIANT), dependency mapping, programme scorecard |
| Runbook generation | `release_manager.generate_runbook()` — automated deployment steps, rollback procedures, pre/post deployment checks |

## Running Tests

```bash
pip install -r requirements.txt
pytest tests/ -v --tb=short
```

## Key Design Decisions

- **Mandatory vs optional checklist items** — `ChecklistItem.mandatory=True` items cannot be waived; `is_blocking` gates release readiness
- **Priority-based contention resolution** — `BookingPriority.CRITICAL > HIGH > NORMAL > LOW`; higher priority booking displaces lower priority with contention logged
- **Automatic delivery standard degradation** — `Supplier._update_delivery_standard()` recalculates on every new incident; CRITICAL open incidents = NON_COMPLIANT; 2+ HIGH open = AT_RISK
- **Complete runbook gate** — `release_readiness` validation requires `runbook.is_complete` (deployment steps + rollback steps + pre-deployment checks all populated)
