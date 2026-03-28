"""Tests for supplier and SI accountability tracker."""

import pytest
from supplier_tracker.supplier_accountability import (
    SupplierAccountabilityTracker, Supplier, SupplierIncident, SupplierDeliverable,
    SupplierStatus, DeliveryStandard, IncidentSeverity,
)


class TestSupplierIncident:
    def test_resolve_incident(self):
        incident = SupplierIncident(
            supplier_name="SI-Alpha",
            description="Environment not set up on time",
            severity=IncidentSeverity.HIGH,
            phase="SIT",
        )
        incident.resolve("SI-Alpha completed environment setup")
        assert incident.resolved is True
        assert incident.resolution == "SI-Alpha completed environment setup"

    def test_empty_resolution_raises(self):
        incident = SupplierIncident(
            supplier_name="SI-Alpha",
            description="Issue",
            severity=IncidentSeverity.LOW,
            phase="SIT",
        )
        with pytest.raises(ValueError, match="cannot be empty"):
            incident.resolve("  ")


class TestSupplierDeliverable:
    def test_not_complete_until_submitted_and_accepted(self):
        d = SupplierDeliverable(name="Test Report", due_date="2026-04-01", owner="SI-Alpha")
        assert not d.is_complete
        d.submitted = True
        assert not d.is_complete
        d.accepted = True
        assert d.is_complete


class TestSupplier:
    def test_valid_supplier(self):
        s = Supplier(name="SI-Alpha", contact="alice@si.com", scope="Salesforce integration layer")
        assert s.delivery_standard == DeliveryStandard.COMPLIANT

    def test_empty_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            Supplier(name="", contact="a@b.com", scope="Testing")

    def test_empty_scope_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            Supplier(name="SI-Alpha", contact="a@b.com", scope="")

    def test_critical_incident_makes_non_compliant(self):
        s = Supplier(name="SI-Alpha", contact="a@b.com", scope="Integration")
        incident = SupplierIncident("SI-Alpha", "Production outage", IncidentSeverity.CRITICAL, "PROD")
        s.add_incident(incident)
        assert s.delivery_standard == DeliveryStandard.NON_COMPLIANT

    def test_two_high_incidents_makes_at_risk(self):
        s = Supplier(name="SI-Alpha", contact="a@b.com", scope="Integration")
        for _ in range(2):
            s.add_incident(SupplierIncident("SI-Alpha", "Delay", IncidentSeverity.HIGH, "SIT"))
        assert s.delivery_standard == DeliveryStandard.AT_RISK

    def test_resolved_incidents_dont_count(self):
        s = Supplier(name="SI-Alpha", contact="a@b.com", scope="Integration")
        incident = SupplierIncident("SI-Alpha", "Issue", IncidentSeverity.CRITICAL, "SIT")
        incident.resolve("Fixed")
        s.add_incident(incident)
        assert s.delivery_standard == DeliveryStandard.COMPLIANT

    def test_open_incidents_property(self):
        s = Supplier(name="SI-Alpha", contact="a@b.com", scope="Integration")
        i1 = SupplierIncident("SI-Alpha", "Issue 1", IncidentSeverity.LOW, "SIT")
        i2 = SupplierIncident("SI-Alpha", "Issue 2", IncidentSeverity.LOW, "UAT")
        i1.resolve("Fixed")
        s.add_incident(i1)
        s.add_incident(i2)
        assert len(s.open_incidents) == 1

    def test_scorecard(self):
        s = Supplier(name="SI-Alpha", contact="a@b.com", scope="Integration")
        d = SupplierDeliverable(name="Report", due_date="2026-04-01", owner="SI-Alpha")
        d.submitted = True
        d.accepted = True
        s.add_deliverable(d)
        card = s.scorecard
        assert card["on_time_pct"] == 100.0
        assert card["deliverables_completed"] == 1


class TestSupplierAccountabilityTracker:
    def setup_method(self):
        self.tracker = SupplierAccountabilityTracker("CRM-Transformation")
        self.si_alpha = Supplier(name="SI-Alpha", contact="a@si.com", scope="Core SF implementation")
        self.si_beta = Supplier(name="SI-Beta", contact="b@si.com", scope="Integration layer")
        self.tracker.register_supplier(self.si_alpha)
        self.tracker.register_supplier(self.si_beta)

    def test_empty_programme_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            SupplierAccountabilityTracker("")

    def test_duplicate_supplier_raises(self):
        dup = Supplier(name="SI-Alpha", contact="a@b.com", scope="Dup")
        with pytest.raises(ValueError, match="already registered"):
            self.tracker.register_supplier(dup)

    def test_get_supplier(self):
        s = self.tracker.get_supplier("SI-Alpha")
        assert s is not None
        assert s.name == "SI-Alpha"

    def test_get_unknown_supplier_returns_none(self):
        assert self.tracker.get_supplier("Unknown") is None

    def test_log_incident(self):
        incident = self.tracker.log_incident(
            "SI-Alpha", "Missed deployment window", IncidentSeverity.HIGH, "SIT"
        )
        assert incident.severity == IncidentSeverity.HIGH
        assert len(self.si_alpha.incidents) == 1

    def test_log_incident_unknown_supplier_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.tracker.log_incident("Unknown", "Issue", IncidentSeverity.LOW, "SIT")

    def test_resolve_incident(self):
        self.tracker.log_incident("SI-Alpha", "Issue", IncidentSeverity.HIGH, "SIT")
        self.tracker.resolve_incident("SI-Alpha", 0, "Environment setup completed")
        assert self.si_alpha.incidents[0].resolved is True

    def test_resolve_out_of_range_raises(self):
        with pytest.raises(IndexError):
            self.tracker.resolve_incident("SI-Alpha", 99, "Fix")

    def test_register_dependency(self):
        self.tracker.register_dependency("SI-Beta", "SI-Alpha")
        deps = self.tracker.get_dependencies("SI-Beta")
        assert "SI-Alpha" in deps

    def test_duplicate_dependency_raises(self):
        self.tracker.register_dependency("SI-Beta", "SI-Alpha")
        with pytest.raises(ValueError, match="already registered"):
            self.tracker.register_dependency("SI-Beta", "SI-Alpha")

    def test_dependency_unknown_supplier_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.tracker.register_dependency("Unknown", "SI-Alpha")

    def test_get_dependencies_empty(self):
        assert self.tracker.get_dependencies("SI-Alpha") == []

    def test_programme_scorecard(self):
        self.tracker.log_incident("SI-Alpha", "Critical issue", IncidentSeverity.CRITICAL, "UAT")
        scorecard = self.tracker.get_programme_scorecard()
        assert "SI-Alpha" in scorecard["non_compliant"]
        assert scorecard["total_suppliers"] == 2

    def test_suspend_supplier(self):
        self.tracker.suspend_supplier("SI-Alpha", reason="Repeated non-compliance")
        assert self.si_alpha.status == SupplierStatus.SUSPENDED

    def test_suspend_unknown_supplier_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.tracker.suspend_supplier("Unknown", reason="Test")

    def test_all_suppliers_count(self):
        assert len(self.tracker.all_suppliers) == 2
