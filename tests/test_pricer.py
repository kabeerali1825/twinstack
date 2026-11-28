"""Pricer post-processing with a fake menu and a fake model reply (no network, no spend)."""
from app import llm
from app.agents import pricer
from app.models import Component, Option, RunState

ROWS = [  # what the menu offered for a serverless SQL database (Australia run)
    {"productName": "SQL Database General Purpose - Serverless - Compute Gen5", "skuName": "4 vCore",
     "meterName": "vCore", "unitOfMeasure": "1 Hour", "unitPrice": 0.7, "armSkuName": "", "armRegionName": "australiaeast"},
    {"productName": "SQL Database Single/Elastic Pool General Purpose - Compute Gen5", "skuName": "4 vCore",
     "meterName": "Zone Redundancy vCore", "unitOfMeasure": "1 Hour", "unitPrice": 0.3, "armSkuName": "", "armRegionName": "australiaeast"},
]


def test_serverless_sql_gets_no_license_and_no_unstated_zone_redundancy(monkeypatch):
    s = RunState(components=[Component(id="c2", service="SQL Database", sku="4 vCore", region="australiaeast",
                                       details="General Purpose tier, 4 vCore, serverless compute, 100 GB storage")])
    s.options = [Option(id="c2.orig", component_id="c2", service="SQL Database", sku="4 vCore",
                        details=s.components[0].details, is_original=True)]
    monkeypatch.setattr(pricer, "menu", lambda o, region: ROWS)
    monkeypatch.setattr(pricer, "query", lambda flt: ({"type": "Consumption", "unitOfMeasure": "1 GB/Month",
                                                       "skuName": "x", "meterName": "x"},))
    reply = pricer._Out(options=[pricer._OptionPicks(option_id="c2.orig", meters=[
        pricer._Pick(index=0, count=1, active_fraction=0.3, why="serverless compute"),
        pricer._Pick(index=1, count=1, active_fraction=0.14, why="Placeholder removed below"),  # seen live
    ])])
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: reply)

    pricer.run(s)
    meters = [m.meter for m in s.options[0].meters]
    assert "Zone Redundancy vCore" not in meters
    assert not any("License" in m.product for m in s.options[0].meters)  # serverless includes the license
    assert meters[0] == "vCore" and any("Data Stored" in m for m in meters)  # compute + the stated 100 GB
