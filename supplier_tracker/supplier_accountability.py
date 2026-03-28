"""
Supplier & SI Accountability Tracker
Tracks Systems Integrator and third-party supplier performance,
delivery standards adherence, and dependency management for Salesforce programmes.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict
import time


class SupplierStatus(Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    OFFBOARDED = "offboarded"


class DeliveryStandard(Enum):
    COMPLIANT = "compliant"
    AT_RISK = "at_risk"
    NON_COMPLIANT = "non_compliant"


class IncidentSeverity(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class SupplierIncident:
    supplier_name: str
    description: str
    severity: IncidentSeverity
    phase: str
    resolution: str = ""
    resolved: bool = False
    created_at: float = field(default_factory=time.time)

    def resolve(self, resolution: str) -> None:
        if not resolution.strip():
            raise ValueError("Resolution description cannot be empty")
        self.resolution = resolution
        self.resolved = True


@dataclass
class SupplierDeliverable:
    name: str
    due_date: str
    owner: str
    submitted: bool = False
    accepted: bool = False
    notes: str = ""

    @property
    def is_complete(self) -> bool:
        return self.submitted and self.accepted


@dataclass
class Supplier:
    name: str
    contact: str
    scope: str
    status: SupplierStatus = SupplierStatus.ACTIVE
    incidents: List[SupplierIncident] = field(default_factory=list)
    deliverables: List[SupplierDeliverable] = field(default_factory=list)
    delivery_standard: DeliveryStandard = DeliveryStandard.COMPLIANT
    joined_date: str = ""

    def __post_init__(self):
        if not self.name:
            raise ValueError("Supplier name cannot be empty")
        if not self.scope:
            raise ValueError("Supplier scope cannot be empty")

    def add_incident(self, incident: SupplierIncident) -> None:
        self.incidents.append(incident)
        self._update_delivery_standard()

    def add_deliverable(self, deliverable: SupplierDeliverable) -> None:
        self.deliverables.append(deliverable)

    def _update_delivery_standard(self) -> None:
        open_critical = sum(
            1 for i in self.incidents
            if not i.resolved and i.severity == IncidentSeverity.CRITICAL
        )
        open_high = sum(
            1 for i in self.incidents
            if not i.resolved and i.severity == IncidentSeverity.HIGH
        )
        if open_critical > 0:
            self.delivery_standard = DeliveryStandard.NON_COMPLIANT
        elif open_high >= 2:
            self.delivery_standard = DeliveryStandard.AT_RISK
        else:
            self.delivery_standard = DeliveryStandard.COMPLIANT

    @property
    def open_incidents(self) -> List[SupplierIncident]:
        return [i for i in self.incidents if not i.resolved]

    @property
    def total_incidents(self) -> int:
        return len(self.incidents)

    @property
    def scorecard(self) -> Dict:
        total_deliverables = len(self.deliverables)
        completed = sum(1 for d in self.deliverables if d.is_complete)
        on_time_pct = (completed / total_deliverables * 100) if total_deliverables > 0 else 100.0
        return {
            "supplier": self.name,
            "status": self.status.value,
            "delivery_standard": self.delivery_standard.value,
            "total_incidents": self.total_incidents,
            "open_incidents": len(self.open_incidents),
            "deliverables_completed": completed,
            "deliverables_total": total_deliverables,
            "on_time_pct": round(on_time_pct, 1),
        }


class SupplierAccountabilityTracker:
    """
    Tracks SI and third-party supplier performance and accountability
    across a multi-supplier Salesforce programme.
    """

    def __init__(self, programme_name: str):
        if not programme_name:
            raise ValueError("programme_name cannot be empty")
        self.programme_name = programme_name
        self._suppliers: Dict[str, Supplier] = {}
        self._dependency_map: Dict[str, List[str]] = {}  # supplier -> list of blocking suppliers
        self._governance_actions: List[Dict] = []

    def register_supplier(self, supplier: Supplier) -> None:
        if supplier.name in self._suppliers:
            raise ValueError(f"Supplier '{supplier.name}' is already registered")
        self._suppliers[supplier.name] = supplier

    def get_supplier(self, name: str) -> Optional[Supplier]:
        return self._suppliers.get(name)

    def log_incident(
        self,
        supplier_name: str,
        description: str,
        severity: IncidentSeverity,
        phase: str,
    ) -> SupplierIncident:
        supplier = self._suppliers.get(supplier_name)
        if not supplier:
            raise ValueError(f"Supplier '{supplier_name}' not found")

        incident = SupplierIncident(
            supplier_name=supplier_name,
            description=description,
            severity=severity,
            phase=phase,
        )
        supplier.add_incident(incident)
        self._governance_actions.append({
            "action": "incident_logged",
            "supplier": supplier_name,
            "severity": severity.value,
            "timestamp": time.time(),
        })
        return incident

    def resolve_incident(
        self, supplier_name: str, incident_idx: int, resolution: str
    ) -> None:
        supplier = self._suppliers.get(supplier_name)
        if not supplier:
            raise ValueError(f"Supplier '{supplier_name}' not found")
        if incident_idx < 0 or incident_idx >= len(supplier.incidents):
            raise IndexError(f"Incident index {incident_idx} out of range")
        supplier.incidents[incident_idx].resolve(resolution)
        supplier._update_delivery_standard()

    def register_dependency(
        self, supplier_name: str, depends_on: str
    ) -> None:
        """Register that supplier_name is blocked by depends_on."""
        if supplier_name not in self._suppliers:
            raise ValueError(f"Supplier '{supplier_name}' not found")
        if depends_on not in self._suppliers:
            raise ValueError(f"Supplier '{depends_on}' not found")
        if supplier_name not in self._dependency_map:
            self._dependency_map[supplier_name] = []
        if depends_on in self._dependency_map[supplier_name]:
            raise ValueError(f"Dependency '{depends_on}' already registered for '{supplier_name}'")
        self._dependency_map[supplier_name].append(depends_on)

    def get_dependencies(self, supplier_name: str) -> List[str]:
        return self._dependency_map.get(supplier_name, [])

    def get_programme_scorecard(self) -> Dict:
        non_compliant = [
            s for s in self._suppliers.values()
            if s.delivery_standard == DeliveryStandard.NON_COMPLIANT
        ]
        at_risk = [
            s for s in self._suppliers.values()
            if s.delivery_standard == DeliveryStandard.AT_RISK
        ]
        return {
            "programme": self.programme_name,
            "total_suppliers": len(self._suppliers),
            "non_compliant": [s.name for s in non_compliant],
            "at_risk": [s.name for s in at_risk],
            "total_open_incidents": sum(len(s.open_incidents) for s in self._suppliers.values()),
            "governance_actions": len(self._governance_actions),
        }

    def suspend_supplier(self, supplier_name: str, reason: str) -> None:
        supplier = self._suppliers.get(supplier_name)
        if not supplier:
            raise ValueError(f"Supplier '{supplier_name}' not found")
        supplier.status = SupplierStatus.SUSPENDED
        self._governance_actions.append({
            "action": "supplier_suspended",
            "supplier": supplier_name,
            "reason": reason,
            "timestamp": time.time(),
        })

    @property
    def all_suppliers(self) -> List[Supplier]:
        return list(self._suppliers.values())
