"""
Salesforce Release Governance Manager
Enforces release readiness criteria, manages runbooks, and validates deployment
sign-offs across multi-supplier Salesforce delivery programmes.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict
import time


class ReleaseReadinessStatus(Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    READY = "ready"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class ChecklistItemStatus(Enum):
    PENDING = "pending"
    COMPLETE = "complete"
    WAIVED = "waived"
    FAILED = "failed"


class ReleaseRisk(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class ChecklistItem:
    name: str
    owner: str
    mandatory: bool = True
    status: ChecklistItemStatus = ChecklistItemStatus.PENDING
    notes: str = ""
    completed_at: Optional[float] = None

    def complete(self, notes: str = "") -> None:
        self.status = ChecklistItemStatus.COMPLETE
        self.completed_at = time.time()
        if notes:
            self.notes = notes

    def waive(self, reason: str) -> None:
        if self.mandatory:
            raise ValueError(f"Mandatory checklist item '{self.name}' cannot be waived")
        self.status = ChecklistItemStatus.WAIVED
        self.notes = f"Waived: {reason}"

    def fail(self, reason: str) -> None:
        self.status = ChecklistItemStatus.FAILED
        self.notes = f"Failed: {reason}"

    @property
    def is_blocking(self) -> bool:
        return self.mandatory and self.status not in (
            ChecklistItemStatus.COMPLETE,
            ChecklistItemStatus.WAIVED,
        )


@dataclass
class ReleaseRunbook:
    release_name: str
    target_org: str
    deployment_steps: List[str] = field(default_factory=list)
    rollback_steps: List[str] = field(default_factory=list)
    pre_deployment_checks: List[str] = field(default_factory=list)
    post_deployment_checks: List[str] = field(default_factory=list)
    created_by: str = ""
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.release_name:
            raise ValueError("Runbook release_name cannot be empty")
        if not self.target_org:
            raise ValueError("Runbook target_org cannot be empty")

    def add_deployment_step(self, step: str) -> None:
        if not step.strip():
            raise ValueError("Deployment step cannot be empty")
        self.deployment_steps.append(step)

    def add_rollback_step(self, step: str) -> None:
        if not step.strip():
            raise ValueError("Rollback step cannot be empty")
        self.rollback_steps.append(step)

    @property
    def is_complete(self) -> bool:
        return (
            len(self.deployment_steps) > 0
            and len(self.rollback_steps) > 0
            and len(self.pre_deployment_checks) > 0
        )

    @property
    def step_count(self) -> int:
        return len(self.deployment_steps)


@dataclass
class Release:
    name: str
    version: str
    target_org: str
    release_date: str
    risk: ReleaseRisk = ReleaseRisk.MEDIUM
    status: ReleaseReadinessStatus = ReleaseReadinessStatus.NOT_STARTED
    checklist: List[ChecklistItem] = field(default_factory=list)
    runbook: Optional[ReleaseRunbook] = None
    sign_offs: Dict[str, str] = field(default_factory=dict)  # role -> signer name
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.name:
            raise ValueError("Release name cannot be empty")
        if not self.version:
            raise ValueError("Release version cannot be empty")

    def add_checklist_item(self, item: ChecklistItem) -> None:
        self.checklist.append(item)

    def get_checklist_item(self, name: str) -> Optional[ChecklistItem]:
        for item in self.checklist:
            if item.name == name:
                return item
        return None

    def sign_off(self, role: str, signer: str) -> None:
        if not signer.strip():
            raise ValueError("Signer name cannot be empty")
        self.sign_offs[role] = signer

    @property
    def blocking_items(self) -> List[ChecklistItem]:
        return [item for item in self.checklist if item.is_blocking]

    @property
    def is_ready(self) -> bool:
        return len(self.blocking_items) == 0 and len(self.checklist) > 0

    @property
    def completion_pct(self) -> float:
        if not self.checklist:
            return 0.0
        done = sum(
            1 for i in self.checklist
            if i.status in (ChecklistItemStatus.COMPLETE, ChecklistItemStatus.WAIVED)
        )
        return (done / len(self.checklist)) * 100.0


class ReleaseGovernanceManager:
    """
    Central governance manager for Salesforce release management.
    Enforces readiness criteria, manages sign-offs, and generates runbooks.
    """

    MANDATORY_SIGN_OFFS = ["release_manager", "test_lead", "change_advisory_board"]

    def __init__(self, programme_name: str):
        if not programme_name:
            raise ValueError("Programme name cannot be empty")
        self.programme_name = programme_name
        self._releases: Dict[str, Release] = {}
        self._governance_log: List[Dict] = []

    def create_release(
        self,
        name: str,
        version: str,
        target_org: str,
        release_date: str,
        risk: ReleaseRisk = ReleaseRisk.MEDIUM,
    ) -> Release:
        if name in self._releases:
            raise ValueError(f"Release '{name}' already exists in programme '{self.programme_name}'")

        release = Release(
            name=name,
            version=version,
            target_org=target_org,
            release_date=release_date,
            risk=risk,
        )
        self._releases[name] = release
        self._log(f"Release '{name}' created for org '{target_org}' (risk: {risk.value})")
        return release

    def build_standard_checklist(self, release: Release) -> None:
        standard_items = [
            ChecklistItem("Runbook completed and reviewed", owner="release_manager", mandatory=True),
            ChecklistItem("Deployment steps documented", owner="release_manager", mandatory=True),
            ChecklistItem("Rollback plan documented", owner="release_manager", mandatory=True),
            ChecklistItem("SIT sign-off received", owner="test_lead", mandatory=True),
            ChecklistItem("UAT sign-off received", owner="test_lead", mandatory=True),
            ChecklistItem("Regression test pass confirmed", owner="test_lead", mandatory=True),
            ChecklistItem("Environment health verified", owner="env_manager", mandatory=True),
            ChecklistItem("Integration readiness confirmed", owner="integration_lead", mandatory=True),
            ChecklistItem("Data alignment validated", owner="data_lead", mandatory=False),
            ChecklistItem("CAB approval obtained", owner="change_advisory_board", mandatory=True),
        ]
        for item in standard_items:
            release.add_checklist_item(item)

    def validate_release_readiness(self, release_name: str) -> Dict:
        release = self._releases.get(release_name)
        if not release:
            raise ValueError(f"Release '{release_name}' not found")

        blocking = release.blocking_items
        missing_sign_offs = [
            role for role in self.MANDATORY_SIGN_OFFS
            if role not in release.sign_offs
        ]
        has_runbook = release.runbook is not None and release.runbook.is_complete

        ready = len(blocking) == 0 and len(missing_sign_offs) == 0 and has_runbook

        if ready:
            release.status = ReleaseReadinessStatus.READY
        elif blocking or missing_sign_offs or not has_runbook:
            release.status = ReleaseReadinessStatus.BLOCKED

        return {
            "release": release_name,
            "ready": ready,
            "status": release.status.value,
            "completion_pct": release.completion_pct,
            "blocking_items": [i.name for i in blocking],
            "missing_sign_offs": missing_sign_offs,
            "has_runbook": has_runbook,
            "risk": release.risk.value,
        }

    def generate_runbook(
        self,
        release_name: str,
        target_org: str,
        components: List[str],
        created_by: str = "system",
    ) -> ReleaseRunbook:
        release = self._releases.get(release_name)
        if not release:
            raise ValueError(f"Release '{release_name}' not found")

        if not components:
            raise ValueError("Cannot generate runbook with empty component list")

        runbook = ReleaseRunbook(
            release_name=release_name,
            target_org=target_org,
            created_by=created_by,
        )

        # Pre-deployment checks
        runbook.pre_deployment_checks = [
            f"Verify {target_org} environment health and login access",
            "Confirm all supplier deployments are completed and validated",
            "Validate data alignment between source and target environments",
            "Confirm integration endpoints are available",
            "Take backup/snapshot of current metadata state",
        ]

        # Deployment steps
        for i, component in enumerate(components, start=1):
            runbook.add_deployment_step(f"Step {i}: Deploy {component} to {target_org}")
        runbook.add_deployment_step(f"Step {len(components)+1}: Run Apex test suite and validate coverage >= 75%")
        runbook.add_deployment_step(f"Step {len(components)+2}: Execute post-deployment smoke tests")

        # Rollback steps
        runbook.add_rollback_step("Step R1: Assess impact and notify programme lead and CAB")
        runbook.add_rollback_step("Step R2: Execute rollback deployment for failed components")
        runbook.add_rollback_step("Step R3: Validate environment stability post-rollback")
        runbook.add_rollback_step("Step R4: Notify all suppliers and stakeholders of rollback outcome")

        # Post-deployment checks
        runbook.post_deployment_checks = [
            "Confirm all Apex tests pass in target org",
            "Verify integration end-to-end health checks",
            "Perform user acceptance spot-check with test lead",
            "Update deployment log and notify programme stakeholders",
        ]

        release.runbook = runbook
        self._log(f"Runbook generated for release '{release_name}': {len(components)} components, {target_org}")
        return runbook

    def get_release(self, name: str) -> Optional[Release]:
        return self._releases.get(name)

    def get_programme_dashboard(self) -> Dict:
        total = len(self._releases)
        ready = sum(1 for r in self._releases.values() if r.status == ReleaseReadinessStatus.READY)
        blocked = sum(1 for r in self._releases.values() if r.status == ReleaseReadinessStatus.BLOCKED)
        return {
            "programme": self.programme_name,
            "total_releases": total,
            "ready": ready,
            "blocked": blocked,
            "in_progress": total - ready - blocked,
        }

    @property
    def total_releases(self) -> int:
        return len(self._releases)

    def _log(self, message: str) -> None:
        self._governance_log.append({"message": message, "timestamp": time.time()})
