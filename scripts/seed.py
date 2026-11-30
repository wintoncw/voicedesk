#!/usr/bin/env python3
"""Seed the database with sample data for development."""

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.database import get_db_context
from app.core.logging import get_logger, setup_logging
from app.models import Customer, Service, Staff

setup_logging()
logger = get_logger(__name__)
settings = get_settings()
tz = ZoneInfo(settings.business_timezone)


SERVICES = [
    {
        "name": "General Consultation",
        "description": "Standard appointment for health concerns",
        "duration_minutes": 30,
        "price": 75.00,
    },
    {
        "name": "Annual Physical",
        "description": "Comprehensive annual health examination",
        "duration_minutes": 60,
        "price": 150.00,
    },
    {
        "name": "Follow-up Visit",
        "description": "Follow-up for previous treatment",
        "duration_minutes": 15,
        "price": 50.00,
    },
    {
        "name": "Vaccination",
        "description": "Immunization appointment",
        "duration_minutes": 15,
        "price": 25.00,
    },
    {
        "name": "Lab Work",
        "description": "Blood draw and laboratory tests",
        "duration_minutes": 15,
        "price": 35.00,
    },
]

STAFF = [
    {
        "name": "Dr. Sarah Chen",
        "email": "sarah.chen@voicedesk.demo",
        "bio": "Board certified family medicine physician with 10 years experience",
        "working_hours": {
            "monday": [{"start": "09:00", "end": "12:00"}, {"start": "13:00", "end": "17:00"}],
            "tuesday": [{"start": "09:00", "end": "12:00"}, {"start": "13:00", "end": "17:00"}],
            "wednesday": [{"start": "09:00", "end": "12:00"}],
            "thursday": [{"start": "09:00", "end": "12:00"}, {"start": "13:00", "end": "17:00"}],
            "friday": [{"start": "09:00", "end": "12:00"}, {"start": "13:00", "end": "15:00"}],
        },
    },
    {
        "name": "Dr. Michael Rodriguez",
        "email": "michael.rodriguez@voicedesk.demo",
        "bio": "Internal medicine specialist focusing on preventive care",
        "working_hours": {
            "monday": [{"start": "10:00", "end": "14:00"}, {"start": "15:00", "end": "18:00"}],
            "tuesday": [{"start": "10:00", "end": "14:00"}, {"start": "15:00", "end": "18:00"}],
            "wednesday": [{"start": "10:00", "end": "14:00"}, {"start": "15:00", "end": "18:00"}],
            "thursday": [{"start": "10:00", "end": "14:00"}],
            "friday": [{"start": "10:00", "end": "14:00"}, {"start": "15:00", "end": "18:00"}],
        },
    },
    {
        "name": "Nurse Practitioner Lisa Park",
        "email": "lisa.park@voicedesk.demo",
        "bio": "Family nurse practitioner specializing in vaccinations and wellness visits",
        "working_hours": {
            "monday": [{"start": "08:00", "end": "12:00"}, {"start": "13:00", "end": "16:00"}],
            "tuesday": [{"start": "08:00", "end": "12:00"}, {"start": "13:00", "end": "16:00"}],
            "wednesday": [{"start": "08:00", "end": "12:00"}, {"start": "13:00", "end": "16:00"}],
            "thursday": [{"start": "08:00", "end": "12:00"}, {"start": "13:00", "end": "16:00"}],
            "friday": [{"start": "08:00", "end": "12:00"}],
        },
    },
]

# Ofcom UK drama-range numbers (not assigned to real subscribers):
# geographic +44 20 7946 0xxx, mobile +44 7700 900xxx
CUSTOMERS = [
    {
        "phone": "+442079460001",
        "name": "John Smith",
        "email": "john.smith@example.com",
        "preferred_language": "en",
        "notes": "Prefers morning appointments",
    },
    {
        "phone": "+442079460002",
        "name": "Maria Garcia",
        "email": "maria.garcia@example.com",
        "preferred_language": "en",
        "notes": "Spanish speaking, allergic to penicillin",
    },
    {
        "phone": "+447700900123",
        "name": "Wei Zhang",
        "email": "wei.zhang@example.com",
        "preferred_language": "zh",
        "notes": "Mandarin preferred, works evenings",
    },
    {
        "phone": "+447700900456",
        "name": "Emily Johnson",
        "email": "emily.johnson@example.com",
        "preferred_language": "en",
    },
]


async def seed() -> None:
    """Seed the database with sample data."""
    logger.info("starting_database_seed")

    async with get_db_context() as db:
        # Check if already seeded
        from sqlalchemy import select

        existing = await db.execute(select(Service).limit(1))
        if existing.scalars().first():
            logger.info("database_already_seeded")
            return

        # Create services
        services = []
        for svc_data in SERVICES:
            service = Service(**svc_data)
            db.add(service)
            services.append(service)
        logger.info("services_created", count=len(services))

        # Create staff
        staff_members = []
        for staff_data in STAFF:
            staff = Staff(**staff_data)
            db.add(staff)
            staff_members.append(staff)
        logger.info("staff_created", count=len(staff_members))

        # Create customers
        customers = []
        for cust_data in CUSTOMERS:
            customer = Customer(**cust_data)
            db.add(customer)
            customers.append(customer)
        logger.info("customers_created", count=len(customers))

        # Flush so the DB assigns primary keys before bookings reference them
        await db.flush()

        # Create some sample bookings
        from app.models import Booking, BookingStatus

        tomorrow = datetime.now(tz).replace(hour=10, minute=0, second=0, microsecond=0)
        tomorrow += timedelta(days=1)

        bookings_data = [
            {
                "customer": customers[0],
                "service": services[0],  # General Consultation
                "staff": staff_members[0],  # Dr. Chen
                "starts_at": tomorrow,
            },
            {
                "customer": customers[1],
                "service": services[3],  # Vaccination
                "staff": staff_members[2],  # NP Park
                "starts_at": tomorrow + timedelta(hours=1),
            },
            {
                "customer": customers[2],
                "service": services[2],  # Follow-up
                "staff": staff_members[1],  # Dr. Rodriguez
                "starts_at": tomorrow + timedelta(days=1, hours=2),
            },
        ]

        for bk_data in bookings_data:
            service = bk_data["service"]
            booking = Booking(
                customer_id=bk_data["customer"].id,
                service_id=service.id,
                staff_id=bk_data["staff"].id,
                starts_at=bk_data["starts_at"],
                ends_at=bk_data["starts_at"] + timedelta(minutes=service.duration_minutes),
                status=BookingStatus.CONFIRMED,
            )
            db.add(booking)

        logger.info("bookings_created", count=len(bookings_data))

        await db.commit()
        logger.info("database_seed_complete")


if __name__ == "__main__":
    asyncio.run(seed())
