"""Pricer post-processing with a fake menu and a fake model reply (no network, no spend)."""
from app import llm
from app.agents import pricer
from app.models import Component, MeterPick, Option, RunState

ROWS = [  # what the menu offered for a serverless SQL database (Australia run)
    {"productName": "SQL Database General Purpose - Serverless - Compute Gen5", "skuName": "4 vCore",
     "meterName": "vCore", "unitOfMeasure": "1 Hour", "unitPrice": 0.7, "armSkuName": "", "armRegionName": "australiaeast"},
    {"productName": "SQL Database Single/Elastic Pool General Purpose - Compute Gen5", "skuName": "4 vCore",
     "meterName": "Zone Redundancy vCore", "unitOfMeasure": "1 Hour", "unitPrice": 0.3, "armSkuName": "", "armRegionName": "australiaeast"},
]


def test_zone_redundant_storage_picked_by_model_is_replaced_when_zr_is_off(monkeypatch):
    """Seen live: details said 'zone redundancy disabled', the model picked the zone-redundant storage rate."""
    rows = [
        {"productName": "SQL Database Single/Elastic Pool General Purpose - Compute Gen5", "skuName": "4 vCore",
         "meterName": "vCore", "unitOfMeasure": "1 Hour", "unitPrice": 1.0, "armSkuName": "", "armRegionName": "southeastasia"},
        {"productName": "SQL Database Single/Elastic Pool General Purpose - Storage", "skuName": "General Purpose Zone Redundancy",
         "meterName": "General Purpose Zone Redundancy Data Stored", "unitOfMeasure": "1 GB/Month", "unitPrice": 0.276,
         "armSkuName": "", "armRegionName": "southeastasia"},
    ]
    s = RunState(components=[Component(id="c2", service="SQL Database", sku="4 vCore", region="southeastasia",
                                       details="General Purpose, 4 vCores, max size 100 GB, zone redundancy disabled.")])
    s.options = [Option(id="c2.orig", component_id="c2", service="SQL Database", sku="4 vCore",
                        details=s.components[0].details, is_original=True)]
    monkeypatch.setattr(pricer, "menu", lambda o, region: rows)
    monkeypatch.setattr(pricer, "query", lambda flt: ({"type": "Consumption", "unitOfMeasure": "1 GB/Month",
                                                       "skuName": "vCore", "meterName": "vCore"},))  # licence row too
    reply = pricer._Out(options=[pricer._OptionPicks(option_id="c2.orig", meters=[
        pricer._Pick(index=0, count=1), pricer._Pick(index=1, count=1, monthly_usage=100)])])
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: reply)
    pricer.run(s)
    storage = [m for m in s.options[0].meters if "Data Stored" in m.meter]
    assert [(m.sku, m.qty) for m in storage] == [("General Purpose", 100)]  # regular rate, re-added by code


def test_app_gateway_v2_fixed_cost_once_and_10_units_per_instance():
    # Live run: 'WAF_v2, capacity 2 instances' priced as 2 fixed costs + 2 capacity units.
    o = Option(id="c6.orig", component_id="c6", service="Application Gateway", sku="WAF_v2", is_original=True,
               meters=[MeterPick(service="Application Gateway", product="Application Gateway WAF v2", sku="Standard",
                                 meter="Standard Fixed Cost", unit="1/Hour", qty=2),
                       MeterPick(service="Application Gateway", product="Application Gateway WAF v2", sku="Standard",
                                 meter="Standard Capacity Units", unit="1/Hour", qty=2)])
    assert pricer._app_gateway_v2(o, instances=2)
    assert [m.qty for m in o.meters] == [1, 20]
    # Southeast Asia WAF_v2: $0.468 fixed + 20 x $0.0144, 730 h -> $551.88 (Microsoft's rule; both runs were off)
    assert round(730 * (0.468 * o.meters[0].qty + 0.0144 * o.meters[1].qty), 2) == 551.88
    assert not pricer._app_gateway_v2(o, instances=2)  # already right: no change, no warning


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
