"""Tests for Salesforce environment booking manager."""

import pytest
from environment_manager.booking_manager import (
    EnvironmentBookingManager, SalesforceEnvironment, EnvironmentBooking,
    EnvironmentStatus, EnvironmentTier, BookingPriority,
)


class TestSalesforceEnvironment:
    def test_valid_environment(self):
        env = SalesforceEnvironment(name="sit1", tier=EnvironmentTier.SIT, org_alias="sit1")
        assert env.is_available is True

    def test_empty_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            SalesforceEnvironment(name="", tier=EnvironmentTier.SIT, org_alias="sit1")

    def test_empty_org_alias_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            SalesforceEnvironment(name="sit1", tier=EnvironmentTier.SIT, org_alias="")

    def test_booked_env_not_available(self):
        env = SalesforceEnvironment(name="sit1", tier=EnvironmentTier.SIT, org_alias="sit1")
        env.status = EnvironmentStatus.BOOKED
        assert env.is_available is False

    def test_needs_refresh_when_never_refreshed(self):
        env = SalesforceEnvironment(name="sit1", tier=EnvironmentTier.SIT, org_alias="sit1")
        assert env.needs_refresh is True

    def test_no_refresh_needed_after_refresh(self):
        env = SalesforceEnvironment(name="sit1", tier=EnvironmentTier.SIT, org_alias="sit1")
        env.last_refreshed = "2026-04-01"
        assert env.needs_refresh is False


class TestEnvironmentBooking:
    def test_valid_booking(self):
        booking = EnvironmentBooking(
            environment_name="sit1",
            team="Team-A",
            purpose="SIT testing phase",
            start_date="2026-04-01",
            end_date="2026-04-05",
        )
        assert booking.booking_id.startswith("BK-")

    def test_empty_env_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            EnvironmentBooking(
                environment_name="", team="Team-A",
                purpose="SIT", start_date="2026-04-01", end_date="2026-04-05"
            )

    def test_empty_team_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            EnvironmentBooking(
                environment_name="sit1", team="",
                purpose="SIT", start_date="2026-04-01", end_date="2026-04-05"
            )

    def test_empty_dates_raise(self):
        with pytest.raises(ValueError, match="required"):
            EnvironmentBooking(
                environment_name="sit1", team="Team-A",
                purpose="SIT", start_date="", end_date="2026-04-05"
            )


class TestEnvironmentBookingManager:
    def setup_method(self):
        self.mgr = EnvironmentBookingManager(programme_name="CRM-Transformation")
        # Register standard environments
        for name, tier in [("dev1", EnvironmentTier.DEV), ("sit1", EnvironmentTier.SIT),
                            ("uat1", EnvironmentTier.UAT)]:
            env = SalesforceEnvironment(name=name, tier=tier, org_alias=name)
            self.mgr.register_environment(env)

    def _make_booking(self, env_name, team, priority=BookingPriority.NORMAL):
        return EnvironmentBooking(
            environment_name=env_name,
            team=team,
            purpose="Testing",
            start_date="2026-04-01",
            end_date="2026-04-05",
            priority=priority,
        )

    def test_empty_programme_name_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            EnvironmentBookingManager("")

    def test_register_duplicate_environment_raises(self):
        env = SalesforceEnvironment(name="dev1", tier=EnvironmentTier.DEV, org_alias="dev1")
        with pytest.raises(ValueError, match="already registered"):
            self.mgr.register_environment(env)

    def test_book_available_environment(self):
        booking = self._make_booking("sit1", "Team-A")
        success, msg = self.mgr.book_environment(booking)
        assert success is True
        env = self.mgr.get_environment("sit1")
        assert env.status == EnvironmentStatus.BOOKED
        assert env.current_booking.team == "Team-A"

    def test_book_unknown_environment_raises(self):
        booking = self._make_booking("unknown", "Team-A")
        with pytest.raises(ValueError, match="not found"):
            self.mgr.book_environment(booking)

    def test_contention_higher_priority_wins(self):
        low_booking = self._make_booking("sit1", "Team-B", BookingPriority.LOW)
        high_booking = self._make_booking("sit1", "Team-A", BookingPriority.HIGH)
        self.mgr.book_environment(low_booking)
        success, msg = self.mgr.book_environment(high_booking)
        assert success is True
        env = self.mgr.get_environment("sit1")
        assert env.current_booking.team == "Team-A"
        assert len(self.mgr.get_contention_log()) == 1

    def test_contention_equal_priority_rejected(self):
        b1 = self._make_booking("sit1", "Team-A", BookingPriority.NORMAL)
        b2 = self._make_booking("sit1", "Team-B", BookingPriority.NORMAL)
        self.mgr.book_environment(b1)
        success, msg = self.mgr.book_environment(b2)
        assert success is False
        assert "Contention" in msg

    def test_release_environment(self):
        booking = self._make_booking("sit1", "Team-A")
        self.mgr.book_environment(booking)
        self.mgr.release_environment("sit1")
        env = self.mgr.get_environment("sit1")
        assert env.is_available is True
        assert env.current_booking is None

    def test_release_unknown_env_raises(self):
        with pytest.raises(ValueError, match="not found"):
            self.mgr.release_environment("unknown")

    def test_book_maintenance_env_fails(self):
        self.mgr.set_maintenance_window("sit1", "2026-04-01 00:00", "2026-04-01 04:00")
        booking = self._make_booking("sit1", "Team-A")
        success, msg = self.mgr.book_environment(booking)
        assert success is False
        assert "maintenance" in msg

    def test_book_locked_env_fails(self):
        env = self.mgr.get_environment("sit1")
        env.status = EnvironmentStatus.LOCKED
        booking = self._make_booking("sit1", "Team-A")
        success, msg = self.mgr.book_environment(booking)
        assert success is False
        assert "locked" in msg

    def test_book_refreshing_env_fails(self):
        env = self.mgr.get_environment("sit1")
        env.status = EnvironmentStatus.REFRESHING
        booking = self._make_booking("sit1", "Team-A")
        success, msg = self.mgr.book_environment(booking)
        assert success is False
        assert "refreshing" in msg

    def test_schedule_refresh(self):
        result = self.mgr.schedule_refresh("sit1", "2026-04-10", "env_manager")
        assert result["environment"] == "sit1"
        env = self.mgr.get_environment("sit1")
        assert env.last_refreshed == "2026-04-10"
        assert env.data_aligned is True

    def test_refresh_booked_env_raises(self):
        booking = self._make_booking("sit1", "Team-A")
        self.mgr.book_environment(booking)
        with pytest.raises(ValueError, match="while it is booked"):
            self.mgr.schedule_refresh("sit1", "2026-04-10", "env_manager")

    def test_maintenance_window_lifecycle(self):
        self.mgr.set_maintenance_window("sit1", "2026-04-01 00:00", "2026-04-01 04:00")
        env = self.mgr.get_environment("sit1")
        assert env.status == EnvironmentStatus.MAINTENANCE
        self.mgr.end_maintenance("sit1")
        assert env.status == EnvironmentStatus.AVAILABLE

    def test_end_maintenance_non_maintenance_env_raises(self):
        with pytest.raises(ValueError, match="not in maintenance"):
            self.mgr.end_maintenance("sit1")

    def test_get_available_environments(self):
        available = self.mgr.get_available_environments()
        assert len(available) == 3

    def test_get_available_by_tier(self):
        available = self.mgr.get_available_environments(tier=EnvironmentTier.SIT)
        assert len(available) == 1
        assert available[0].name == "sit1"

    def test_available_excludes_booked(self):
        booking = self._make_booking("sit1", "Team-A")
        self.mgr.book_environment(booking)
        available = self.mgr.get_available_environments()
        assert all(e.name != "sit1" for e in available)

    def test_booking_summary(self):
        booking = self._make_booking("sit1", "Team-A")
        self.mgr.book_environment(booking)
        summary = self.mgr.get_booking_summary()
        assert summary["total_environments"] == 3
        assert summary["booked"] == 1
        assert summary["available"] == 2
