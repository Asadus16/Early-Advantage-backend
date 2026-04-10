"""
Seed script: Populates the database with realistic federal opportunity data
based on Christine's sample data + additional generated records.

Usage: PYTHONPATH=. python -m app.scripts.seed_opportunities
"""

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.db.session import async_session_factory
from app.models.opportunity import NoticeType, Opportunity
from app.models.reference import Agency, AgencyType

AGENCIES = [
    ("VETERANS AFFAIRS, DEPARTMENT OF", "VA", "Veterans Affairs", AgencyType.CIVILIAN),
    ("DEPT OF DEFENSE", "DOD", "Defense", AgencyType.DEFENSE),
    ("HEALTH AND HUMAN SERVICES, DEPARTMENT OF", "HHS", "Health and Human Services", AgencyType.CIVILIAN),
    ("GENERAL SERVICES ADMINISTRATION", "GSA", "General Services Administration", AgencyType.CIVILIAN),
    ("NATIONAL AERONAUTICS AND SPACE ADMINISTRATION", "NASA", "NASA", AgencyType.INDEPENDENT),
    ("NATIONAL SCIENCE FOUNDATION", "NSF", "National Science Foundation", AgencyType.INDEPENDENT),
    ("ENERGY, DEPARTMENT OF", "DOE", "Energy", AgencyType.CIVILIAN),
    ("TRANSPORTATION, DEPARTMENT OF", "DOT", "Transportation", AgencyType.CIVILIAN),
    ("STATE, DEPARTMENT OF", "DOS", "State", AgencyType.CIVILIAN),
    ("SOCIAL SECURITY ADMINISTRATION", "SSA", "Social Security Administration", AgencyType.INDEPENDENT),
    ("FEDERAL DEPOSIT INSURANCE CORPORATION", "FDIC", "FDIC", AgencyType.INDEPENDENT),
    ("HOMELAND SECURITY, DEPARTMENT OF", "DHS", "Homeland Security", AgencyType.CIVILIAN),
    ("JUSTICE, DEPARTMENT OF", "DOJ", "Justice", AgencyType.CIVILIAN),
    ("INTERIOR, DEPARTMENT OF THE", "DOI", "Interior", AgencyType.CIVILIAN),
    ("AGRICULTURE, DEPARTMENT OF", "USDA", "Agriculture", AgencyType.CIVILIAN),
]

OPPORTUNITIES = [
    # From Christine's March 19 sample data
    {
        "title": "DSS/CNT Template Minburn",
        "solicitation_number": "SEA-40872",
        "naics_code": "541512",
        "department": "VETERANS AFFAIRS, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "set_aside_code": "SDVOSBC",
        "state": "PA",
        "city": "Pittsburgh",
        "contact_name": "Jefferson Mann",
        "contact_phone": "717-202-5456",
        "contact_email": "jefferson.mann@va.gov",
    },
    {
        "title": "EQUIPMENT - TRACKCORE RFID CABINETS - DETROIT",
        "solicitation_number": "36C25026Q0337",
        "naics_code": "339112",
        "department": "VETERANS AFFAIRS, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "set_aside_code": "SBA",
        "state": "MI",
        "city": "Detroit",
        "contact_name": "Kellie Konopinski",
        "contact_phone": "734-222-4330",
        "contact_email": "kellie.konopinski@va.gov",
    },
    {
        "title": "Professional Service - Network Based Encryption Key Recovery Storage Solution",
        "solicitation_number": "36C10B-NBEKRSS",
        "naics_code": "541519",
        "department": "VETERANS AFFAIRS, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "state": "DC",
        "contact_name": "Dennis Simms",
        "contact_phone": "848-377-5132",
        "contact_email": "dennis.simms@va.gov",
    },
    {
        "title": "DCGS Enterprise Field Support (DEFS)",
        "solicitation_number": "SS-AFLCMC-DEFS-27",
        "naics_code": "541513",
        "department": "DEPT OF DEFENSE",
        "notice_type": NoticeType.SOLICITATION,
        "state": "VA",
        "contact_name": "Barry Frank",
        "contact_phone": "478-926-8404",
        "contact_email": "barry.frank@us.af.mil",
    },
    {
        "title": "DCSA MPP Broad Agency Announcement (BAA)",
        "solicitation_number": "DCSA-MPP-BAA-FY2026",
        "naics_code": "541611",
        "department": "DEPT OF DEFENSE",
        "notice_type": NoticeType.PRESOLICITATION,
        "set_aside_code": "SBA",
        "state": "VA",
    },
    {
        "title": "Flexible Spending Account (FSA) Request for Information (RFI)",
        "solicitation_number": "NSF-FSA-RFI-2026",
        "naics_code": "524292",
        "department": "NATIONAL SCIENCE FOUNDATION",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "VA",
        "contact_email": "chloss@nsf.gov",
    },
    {
        "title": "HAF Judge Advocate (JA) JAX Personnelist Follow-On",
        "solicitation_number": "FA7014-26-R-PK",
        "naics_code": "541611",
        "department": "DEPT OF DEFENSE",
        "notice_type": NoticeType.SOLICITATION,
        "state": "TX",
        "contact_email": "irinieta.tabuyaqona.1@us.af.mil",
    },
    {
        "title": "Intent to Sole Source - Construction Project Services",
        "solicitation_number": "NOI-CC-26-003118",
        "naics_code": "236220",
        "department": "HEALTH AND HUMAN SERVICES, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "state": "AZ",
    },
    {
        "title": "Next Generation (NextGen) Passport Personalization Printers Support",
        "solicitation_number": "19AQMM24R0113",
        "naics_code": "333318",
        "department": "STATE, DEPARTMENT OF",
        "notice_type": NoticeType.SOLICITATION,
        "state": "DC",
        "contact_email": "mejiakj@state.gov",
    },
    {
        "title": "Strategic Budgeting and Congressional Liaison Support Services",
        "solicitation_number": "2026-DOE-AMP-0018",
        "naics_code": "541611",
        "department": "ENERGY, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "state": "WA",
        "contact_email": "megan.harrison@hanford.gov",
    },
    {
        "title": "Post Quantum Cryptography Support for FAA Systems",
        "solicitation_number": "697DCK-26-RFI-PQC",
        "naics_code": "541511",
        "department": "TRANSPORTATION, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "DC",
        "contact_email": "jackson.t.lemay@faa.gov",
    },
    {
        "title": "NSF Tech Labs Launchpad RFI",
        "solicitation_number": "NSF-TIP-TECHLABS-2026-01",
        "naics_code": "541715",
        "department": "NATIONAL SCIENCE FOUNDATION",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "VA",
        "contact_email": "TechLabs@nsf.gov",
    },
    {
        "title": "RFI for FDIC Budget Formulation Tool",
        "solicitation_number": "CORHQ-26-Q-0073",
        "naics_code": "511210",
        "department": "FEDERAL DEPOSIT INSURANCE CORPORATION",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "DC",
        "contact_email": "ellismith@fdic.gov",
    },
    {
        "title": "Research Support Services (Clinical and Scientific)",
        "solicitation_number": "75N98026R00035",
        "naics_code": "541714",
        "department": "HEALTH AND HUMAN SERVICES, DEPARTMENT OF",
        "notice_type": NoticeType.SOLICITATION,
        "set_aside_code": "SBA",
        "state": "MD",
        "contact_email": "melanie.suarez@nih.gov",
    },
    {
        "title": "AI Development and Delivery Support for Mission-Critical Data Workflows",
        "solicitation_number": "N6133126SNQ18",
        "naics_code": "541512",
        "department": "DEPT OF DEFENSE",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "CA",
        "contact_email": "ryan.t.hodges.civ@us.navy.mil",
    },
    # Additional realistic records
    {
        "title": "Cloud Migration Services for Legacy HR Systems",
        "solicitation_number": "GSA-FAS-2026-0042",
        "naics_code": "541512",
        "department": "GENERAL SERVICES ADMINISTRATION",
        "notice_type": NoticeType.PRESOLICITATION,
        "set_aside_code": "SBA",
        "state": "DC",
        "contact_name": "Sarah Mitchell",
        "contact_email": "sarah.mitchell@gsa.gov",
    },
    {
        "title": "Cybersecurity Assessment and Penetration Testing",
        "solicitation_number": "DHS-CISA-2026-RFI-009",
        "naics_code": "541519",
        "department": "HOMELAND SECURITY, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "set_aside_code": "8A",
        "state": "VA",
        "contact_name": "James Rodriguez",
        "contact_email": "james.rodriguez@cisa.dhs.gov",
    },
    {
        "title": "Enterprise Data Analytics Platform Modernization",
        "solicitation_number": "DOJ-JMD-2026-0155",
        "naics_code": "541511",
        "department": "JUSTICE, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "set_aside_code": "WOSB",
        "state": "DC",
        "contact_name": "Maria Chen",
        "contact_email": "maria.chen@usdoj.gov",
    },
    {
        "title": "Wildfire Detection Drone Network Installation",
        "solicitation_number": "DOI-BLM-2026-SS-0034",
        "naics_code": "334511",
        "department": "INTERIOR, DEPARTMENT OF THE",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "MT",
        "contact_name": "Kevin Torres",
        "contact_email": "kevin.torres@blm.gov",
    },
    {
        "title": "Agricultural Supply Chain Tracking Software",
        "solicitation_number": "USDA-AMS-2026-RFI-012",
        "naics_code": "511210",
        "department": "AGRICULTURE, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "set_aside_code": "HZC",
        "state": "MO",
        "contact_name": "Linda Patel",
        "contact_email": "linda.patel@usda.gov",
    },
    {
        "title": "Medical Records Digitization and OCR Processing",
        "solicitation_number": "VA-MED-2026-DIGI-008",
        "naics_code": "518210",
        "department": "VETERANS AFFAIRS, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "set_aside_code": "SDVOSBC",
        "state": "TX",
        "contact_name": "Robert Williams",
        "contact_email": "robert.williams4@va.gov",
    },
    {
        "title": "Zero Trust Architecture Implementation Support",
        "solicitation_number": "NASA-OCIO-2026-ZTA",
        "naics_code": "541512",
        "department": "NATIONAL AERONAUTICS AND SPACE ADMINISTRATION",
        "notice_type": NoticeType.PRESOLICITATION,
        "state": "FL",
        "contact_name": "Diana Park",
        "contact_email": "diana.park@nasa.gov",
    },
    {
        "title": "Language Translation Services for Refugee Processing",
        "solicitation_number": "DOS-CA-2026-LANG-003",
        "naics_code": "541930",
        "department": "STATE, DEPARTMENT OF",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "set_aside_code": "SBA",
        "state": "NY",
        "contact_email": "translationservices@state.gov",
    },
    {
        "title": "Electric Vehicle Fleet Conversion Study",
        "solicitation_number": "GSA-FAS-2026-EV-015",
        "naics_code": "541620",
        "department": "GENERAL SERVICES ADMINISTRATION",
        "notice_type": NoticeType.SOURCES_SOUGHT,
        "state": "DC",
        "contact_name": "Alex Kim",
        "contact_email": "alex.kim@gsa.gov",
    },
    {
        "title": "Facility Security Officer Training Program",
        "solicitation_number": "DOE-NNSA-2026-FSO-021",
        "naics_code": "611430",
        "department": "ENERGY, DEPARTMENT OF",
        "notice_type": NoticeType.PRESOLICITATION,
        "set_aside_code": "8A",
        "state": "NM",
        "contact_email": "fso.training@nnsa.doe.gov",
    },
]


async def seed() -> None:
    async with async_session_factory() as db:
        # Create agencies
        agency_map: dict[str, uuid.UUID] = {}

        for name, abbr, dept, atype in AGENCIES:
            result = await db.execute(select(Agency).where(Agency.name == name))
            agency = result.scalar_one_or_none()

            if agency is None:
                agency = Agency(
                    name=name,
                    abbreviation=abbr,
                    department=dept,
                    agency_type=atype,
                )
                db.add(agency)
                await db.flush()

            agency_map[name] = agency.id

        # Create opportunities
        now = datetime.now(timezone.utc)
        base_date = date.today()
        created = 0

        for i, opp_data in enumerate(OPPORTUNITIES):
            sol_num = opp_data.get("solicitation_number")

            # Skip if already exists
            result = await db.execute(
                select(Opportunity).where(
                    Opportunity.solicitation_number == sol_num
                )
            )

            if result.scalar_one_or_none() is not None:
                continue

            dept = opp_data.pop("department", None)
            agency_id = agency_map.get(dept) if dept else None

            posted = base_date - timedelta(days=(len(OPPORTUNITIES) - i))
            deadline = base_date + timedelta(days=(7 + i * 2))

            opp = Opportunity(
                agency_id=agency_id,
                department=dept,
                posted_date=posted,
                response_deadline=datetime(
                    deadline.year, deadline.month, deadline.day,
                    17, 0, 0, tzinfo=timezone.utc,
                ),
                country="USA",
                is_active=True,
                synced_at=now,
                sam_gov_link=f"https://sam.gov/opp/{uuid.uuid4().hex}/view",
                notice_id=uuid.uuid4().hex,
                **opp_data,
            )

            db.add(opp)
            created += 1

        await db.commit()
        print(f"Seeded {len(agency_map)} agencies and {created} opportunities.")


if __name__ == "__main__":
    asyncio.run(seed())
