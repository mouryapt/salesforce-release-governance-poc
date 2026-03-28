"""
Salesforce Environment Booking Manager
Manages environment allocation, resolves contention between delivery teams,
and tracks refresh cycles for multi-org Salesforce sandbox hierarchies.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict, Tuple
import time


class EnvironmentStatus(Enum):
    AVAILABLE = "available"
    BOOKED = "booked"
    REFRESHING = "refreshing"
    MAINTENANCE = "maintenance"
    LOCKED = "locked"


class EnvironmentTier(Enum):
    DEV = "dev"
    SIT = "sit"
    UAT = "uat"
    STAGING = "staging"
    PRODUCTION = "production"


class BookingPriority(Enum):
    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class EnvironmentBooking:
    environment_name: str
    team: str
    purpose: str
    start_date: str
    end_date: str
    priority: BookingPriority = BookingPriority.NORMAL
    booking_id: str = ""
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.environment_name:
            raise ValueError("environment_name cannot be empty")
        if not self.team:
            raise ValueError("team cannot be empty")
        if not self.start_date or not self.end_date:
            raise ValueError("start_date and end_date are required")
        if not self.booking_id:
            self.booking_id = f"BK-{int(self.created_at)}"


@dataclass
class SalesforceEnvironment:
    name: str
    tier: EnvironmentTier
    org_alias: str
    status: EnvironmentStatus = EnvironmentStatus.AVAILABLE
    current_booking: Optional[EnvironmentBooking] = None
    last_refreshed: Optional[str] = None
    refresh_interval_days: int = 30
    data_aligned: bool = True
    notes: str = ""

    def __post_init__(self):
        if not self.name:
            raise ValueError("Environment name cannot be empty")
        if not self.org_alias:
            raise ValueError("org_alias cannot be empty")

    @property
    def is_available(self) -> bool:
        return self.status == EnvironmentStatus.AVAILABLE and self.current_booking is None

    @property
    def needs_refresh(self) -> bool:
        # In a real system this would check actual dates
        return self.last_refreshed is None


class EnvironmentBookingManager:
    """
    Manages the environment booking calendar for a Salesforce programme.
    Resolves contention between development and testing teams.
    """

    def __init__(self, programme_name: str):
        if not programme_name:
            raise ValueError("programme_name cannot be empty")
        self.programme_name = programme_name
        self._environments: Dict[str, SalesforceEnvironment] = {}
        self._bookings: Dict[str, EnvironmentBooking] = {}
        self._contention_log: List[Dict] = []
        self._refresh_history: List[Dict] = []

    def register_environment(self, env: SalesforceEnvironment) -> None:
        if env.name in self._environments:
            raise ValueError(f"Environment '{env.name}' is already registered")
        self._environments[env.name] = env

    def get_environment(self, name: str) -> Optional[SalesforceEnvironment]:
        return self._environments.get(name)

    def book_environment(
        self, booking: EnvironmentBooking
    ) -> Tuple[bool, str]:
        """
        Attempt to book an environment. Returns (success, message).
        Detects and resolves contention based on priority.
        """
        env = self._environments.get(booking.environment_name)
        if not env:
            raise ValueError(f"Environment '{booking.environment_name}' not found")

        if env.status == EnvironmentStatus.MAINTENANCE:
            return False, f"Environment '{booking.environment_name}' is under maintenance"

        if env.status == EnvironmentStatus.LOCKED:
            return False, f"Environment '{booking.environment_name}' is locked"

        if env.status == EnvironmentStatus.REFRESHING:
            return False, f"Environment '{booking.environment_name}' is currently refreshing"

        # Check for existing booking
        if env.current_booking:
            existing = env.current_booking
            if booking.priority.value > existing.priority.value:
                # Higher priority wins — log contention and override
                self._log_contention(
                    env.name,
                    existing.team,
                    booking.team,
                    "Higher priority booking displaced existing booking",
                )
                self._bookings.pop(existing.booking_id, None)
                env.current_booking = booking
                env.status = EnvironmentStatus.BOOKED
                self._bookings[booking.booking_id] = booking
                return True, f"Booked (displaced {existing.team} — lower priority)"
            else:
                self._log_contention(
                    env.name,
                    booking.team,
                    existing.team,
                    "Booking rejected — existing booking has equal or higher priority",
                )
                return False, f"Contention: '{booking.environment_name}' already booked by '{existing.team}'"

        # Environment is available
        env.current_booking = booking
        env.status = EnvironmentStatus.BOOKED
        self._bookings[booking.booking_id] = booking
        return True, "Booked successfully"

    def release_environment(self, environment_name: str) -> None:
        env = self._environments.get(environment_name)
        if not env:
            raise ValueError(f"Environment '{environment_name}' not found")
        if env.current_booking:
            booking_id = env.current_booking.booking_id
            self._bookings.pop(booking_id, None)
        env.current_booking = None
        env.status = EnvironmentStatus.AVAILABLE

    def schedule_refresh(self, environment_name: str, refresh_date: str, requested_by: str) -> Dict:
        env = self._environments.get(environment_name)
        if not env:
            raise ValueError(f"Environment '{environment_name}' not found")
        if env.status == EnvironmentStatus.BOOKED:
            raise ValueError(
                f"Cannot refresh '{environment_name}' while it is booked by '{env.current_booking.team}'"
            )
        env.status = EnvironmentStatus.REFRESHING
        # Simulate refresh completion
        env.last_refreshed = refresh_date
        env.data_aligned = True
        env.status = EnvironmentStatus.AVAILABLE

        record = {
            "environment": environment_name,
            "refresh_date": refresh_date,
            "requested_by": requested_by,
            "timestamp": time.time(),
        }
        self._refresh_history.append(record)
        return record

    def set_maintenance_window(self, environment_name: str, start: str, end: str) -> None:
        env = self._environments.get(environment_name)
        if not env:
            raise ValueError(f"Environment '{environment_name}' not found")
        env.status = EnvironmentStatus.MAINTENANCE
        env.notes = f"Maintenance window: {start} → {end}"

    def end_maintenance(self, environment_name: str) -> None:
        env = self._environments.get(environment_name)
        if not env:
            raise ValueError(f"Environment '{environment_name}' not found")
        if env.status != EnvironmentStatus.MAINTENANCE:
            raise ValueError(f"Environment '{environment_name}' is not in maintenance")
        env.status = EnvironmentStatus.AVAILABLE
        env.notes = ""

    def get_available_environments(
        self, tier: Optional[EnvironmentTier] = None
    ) -> List[SalesforceEnvironment]:
        available = [e for e in self._environments.values() if e.is_available]
        if tier:
            available = [e for e in available if e.tier == tier]
        return available

    def get_booking_summary(self) -> Dict:
        total = len(self._environments)
        booked = sum(1 for e in self._environments.values() if e.status == EnvironmentStatus.BOOKED)
        available = sum(1 for e in self._environments.values() if e.is_available)
        maintenance = sum(1 for e in self._environments.values() if e.status == EnvironmentStatus.MAINTENANCE)
        return {
            "programme": self.programme_name,
            "total_environments": total,
            "booked": booked,
            "available": available,
            "maintenance": maintenance,
            "contention_incidents": len(self._contention_log),
            "refreshes_scheduled": len(self._refresh_history),
        }

    def get_contention_log(self) -> List[Dict]:
        return list(self._contention_log)

    def _log_contention(
        self,
        environment: str,
        displaced_team: str,
        winning_team: str,
        resolution: str,
    ) -> None:
        self._contention_log.append({
            "environment": environment,
            "displaced_team": displaced_team,
            "winning_team": winning_team,
            "resolution": resolution,
            "timestamp": time.time(),
        })

    @property
    def all_environments(self) -> List[SalesforceEnvironment]:
        return list(self._environments.values())
