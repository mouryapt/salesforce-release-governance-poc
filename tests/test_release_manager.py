"""Tests for Salesforce release governance manager."""

import pytest
from release_governance.release_manager import (
    ReleaseGovernanceManager, Release, ReleaseRunbook,
    ChecklistItem, ChecklistItemStatus, ReleaseReadinessStatus,
    ReleaseRisk,
)


class TestChecklistItem:
    def test_complete_item(self):
        item = ChecklistItem(name="SIT sign-off", owner="test_lead")
        item.complete(notes="Signed off by QA team")
        assert item.status == ChecklistItemStatus.COMPLETE
        assert item.completed_at is not None
        assert not item.is_blocking

    def test_mandatory_item_not_waivable(self):
        item = ChecklistItem(name="UAT sign-off", owner="test_lead", mandatory=True)
        with pytest.raises(ValueError, match="cannot be waived"):
            item.waive("too hard")

    def test_optional_item_can_be_waived(self):
        item = ChecklistItem(name="Data alignment", owner="data_lead", mandatory=False)
        item.waive("Data confirmed by email")
        assert item.status == ChecklistItemStatus.WAIVED
        assert not item.is_blocking

    def test_fail_item(self):
        item = ChecklistItem(name="Regression tests", owner="test_lead")
        item.fail("20 test failures in regression suite")
        assert item.status == ChecklistItemStatus.FAILED
        assert item.is_blocking

    def test_pending_mandatory_is_blocking(self):
        item = ChecklistItem(name="CAB approval", owner="cab", mandatory=True)
        assert item.is_blocking is True

    def test_pending_optional_is_not_blocking(self):
        item = ChecklistItem(name="Optional check", owner="team", mandatory=False)
        assert item.is_blocking is False


class TestReleaseRunbook:
    def test_valid_runbook_creation(self):
        rb = ReleaseRunbook(release_name="v1.0", target_org="sit1")
        assert rb.release_name == "v1.0"
        assert rb.step_count == 0

    def test_empty_release_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            ReleaseRunbook(release_name="", target_org="sit1")

    def test_empty_target_org_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            ReleaseRunbook(release_name="v1.0", target_org="")

    def test_add_deployment_step(self):
        rb = ReleaseRunbook(release_name="v1.0", target_org="sit1")
        rb.add_deployment_step("Deploy AccountService to SIT")
        assert rb.step_count == 1

    def test_empty_step_raises(self):
        rb = ReleaseRunbook(release_name="v1.0", target_org="sit1")
        with pytest.raises(ValueError, match="cannot be empty"):
            rb.add_deployment_step("   ")

    def test_add_rollback_step(self):
        rb = ReleaseRunbook(release_name="v1.0", target_org="sit1")
        rb.add_rollback_step("Rollback AccountService")
        assert len(rb.rollback_steps) == 1

    def test_is_complete_requires_all_sections(self):
        rb = ReleaseRunbook(release_name="v1.0", target_org="sit1")
        assert not rb.is_complete
        rb.add_deployment_step("Deploy X")
        rb.add_rollback_step("Rollback X")
        rb.pre_deployment_checks = ["Check health"]
        assert rb.is_complete


class TestRelease:
    def test_valid_release(self):
        rel = Release(
            name="Sprint-14",
            version="1.14.0",
            target_org="sit1",
            release_date="2026-04-01",
        )
        assert rel.name == "Sprint-14"
        assert rel.status == ReleaseReadinessStatus.NOT_STARTED

    def test_empty_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            Release(name="", version="1.0", target_org="sit1", release_date="2026-04-01")

    def test_sign_off(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        rel.sign_off("release_manager", "Mourya P")
        assert rel.sign_offs["release_manager"] == "Mourya P"

    def test_empty_signer_raises(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        with pytest.raises(ValueError, match="Signer name cannot be empty"):
            rel.sign_off("test_lead", "")

    def test_completion_pct_no_items(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        assert rel.completion_pct == 0.0

    def test_completion_pct_partial(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        item1 = ChecklistItem(name="Item1", owner="team")
        item2 = ChecklistItem(name="Item2", owner="team")
        item1.complete()
        rel.add_checklist_item(item1)
        rel.add_checklist_item(item2)
        assert rel.completion_pct == 50.0

    def test_is_ready_with_all_complete(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        item = ChecklistItem(name="Item1", owner="team")
        item.complete()
        rel.add_checklist_item(item)
        assert rel.is_ready is True

    def test_is_not_ready_with_blocking_items(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        rel.add_checklist_item(ChecklistItem(name="Pending", owner="team", mandatory=True))
        assert rel.is_ready is False

    def test_blocking_items_filtered(self):
        rel = Release(name="R1", version="1.0", target_org="sit1", release_date="2026-04-01")
        mandatory = ChecklistItem(name="Mandatory", owner="team", mandatory=True)
        optional = ChecklistItem(name="Optional", owner="team", mandatory=False)
        rel.add_checklist_item(mandatory)
        rel.add_checklist_item(optional)
        assert len(rel.blocking_items) == 1
        assert rel.blocking_items[0].name == "Mandatory"


class TestReleaseGovernanceManager:
    def setup_method(self):
        self.mgr = ReleaseGovernanceManager(programme_name="CRM-Transformation")

    def test_create_release(self):
        rel = self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        assert rel.name == "Sprint-14"
        assert self.mgr.total_releases == 1

    def test_duplicate_release_raises(self):
        self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        with pytest.raises(ValueError, match="already exists"):
            self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-02")

    def test_empty_programme_name_raises(self):
        with pytest.raises(ValueError, match="Programme name cannot be empty"):
            ReleaseGovernanceManager("")

    def test_build_standard_checklist(self):
        rel = self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        self.mgr.build_standard_checklist(rel)
        assert len(rel.checklist) == 10
        # Verify mandatory items present
        mandatory = [i for i in rel.checklist if i.mandatory]
        assert len(mandatory) == 9  # all except "Data alignment validated"

    def test_validate_readiness_blocked(self):
        rel = self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        self.mgr.build_standard_checklist(rel)
        result = self.mgr.validate_release_readiness("Sprint-14")
        assert result["ready"] is False
        assert result["status"] == ReleaseReadinessStatus.BLOCKED.value
        assert len(result["blocking_items"]) > 0

    def test_validate_readiness_unknown_release_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.mgr.validate_release_readiness("Unknown")

    def test_generate_runbook(self):
        self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        runbook = self.mgr.generate_runbook(
            "Sprint-14", "sit1",
            ["AccountService", "ContactService", "OpportunityTrigger"],
            created_by="release_manager"
        )
        assert runbook.is_complete
        assert runbook.step_count == 5  # 3 components + apex test + smoke test
        assert len(runbook.rollback_steps) == 4
        assert len(runbook.pre_deployment_checks) == 5

    def test_generate_runbook_empty_components_raises(self):
        self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        with pytest.raises(ValueError, match="empty component list"):
            self.mgr.generate_runbook("Sprint-14", "sit1", [])

    def test_generate_runbook_unknown_release_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.mgr.generate_runbook("Unknown", "sit1", ["Component"])

    def test_validate_full_readiness_passes(self):
        rel = self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        self.mgr.build_standard_checklist(rel)
        # Complete all checklist items
        for item in rel.checklist:
            if item.mandatory:
                item.complete()
            else:
                item.waive("Acceptable for this release")
        # Add required sign-offs
        rel.sign_off("release_manager", "Mourya P")
        rel.sign_off("test_lead", "QA Team")
        rel.sign_off("change_advisory_board", "CAB Chair")
        # Generate runbook
        self.mgr.generate_runbook("Sprint-14", "sit1", ["AccountService"])
        result = self.mgr.validate_release_readiness("Sprint-14")
        assert result["ready"] is True
        assert result["status"] == ReleaseReadinessStatus.READY.value
        assert result["missing_sign_offs"] == []

    def test_programme_dashboard(self):
        self.mgr.create_release("R1", "1.0", "sit1", "2026-04-01")
        self.mgr.create_release("R2", "2.0", "uat1", "2026-04-15")
        dashboard = self.mgr.get_programme_dashboard()
        assert dashboard["total_releases"] == 2
        assert dashboard["programme"] == "CRM-Transformation"

    def test_missing_sign_offs_reported(self):
        self.mgr.create_release("Sprint-14", "1.14.0", "sit1", "2026-04-01")
        self.mgr.build_standard_checklist(rel := self.mgr.get_release("Sprint-14"))
        for item in rel.checklist:
            item.complete()
        self.mgr.generate_runbook("Sprint-14", "sit1", ["Cls"])
        result = self.mgr.validate_release_readiness("Sprint-14")
        assert len(result["missing_sign_offs"]) == 3  # All 3 mandatory sign-offs missing
