"""Synthetic "Northstar Ops" data. Every name here is invented."""

APPROVALS = [
    {
        "id": "AP-1001",
        "title": "Freight invoice #4471",
        "customer": "Kestrel Logistics",
        "amount": "₹1,84,000",
    },
    {
        "id": "AP-1002",
        "title": "Cold-chain sensor order",
        "customer": "Harbor Foods",
        "amount": "₹62,500",
    },
    {
        "id": "AP-1003",
        "title": "Warehouse lease renewal",
        "customer": "Juniper Retail",
        "amount": "₹9,40,000",
    },
    {
        "id": "AP-1004",
        "title": "Driver onboarding batch",
        "customer": "Kestrel Logistics",
        "amount": "₹38,200",
    },
    {"id": "AP-1005", "title": "Returns audit", "customer": "Orchid Pharma", "amount": "₹15,750"},
]

CUSTOMERS = [
    "Kestrel Logistics",
    "Harbor Foods",
    "Juniper Retail",
    "Orchid Pharma",
    "Pinecrest Clinics",
]

KPIS = {"open": 5, "overdue": 1, "approved_today": 3, "avg_hours": 6.5}
