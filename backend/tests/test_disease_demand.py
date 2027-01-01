from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.disease_demand import DiseaseDemandService
from app.services.disease_features import asof_events, report_features, signature, demand_metrics
from app.services.data_service import PharmaShieldDataService


def observation(cases=10, available="2025-04-10", event="MH/MBS/2025/14/1"):
    return {"event_id":event,"region":"Mumbai","disease":"Chickenpox","reported_cases":cases,
            "assumed_available_at":available,"report_week_end":available}


def test_features_exclude_future_observations_and_revisions():
    rows=[observation(),observation(50,"2025-04-20"),observation(20,"2025-05-01",event="other")]
    assert asof_events(rows,"2025-04-15")[0]["reported_cases"]==10
    assert len(asof_events(rows,"2025-04-21"))==1
    earlier=report_features(rows,"2025-04-15","Mumbai","Chickenpox")
    assert earlier==report_features(rows[:1],"2025-04-15","Mumbai","Chickenpox")
    assert report_features(rows,"2025-04-15","Hyderabad","Chickenpox")==[0,0,0,0]
    assert asof_events(rows,"2025-04-09")==[]


def test_recursive_horizon_does_not_see_new_reports():
    rows=[observation(10,"2025-04-10"),observation(80,"2025-04-17",event="new")]
    frozen=report_features(rows,"2025-04-18","Mumbai","Chickenpox",knowledge_cutoff="2025-04-15")
    assert frozen==report_features(rows[:1],"2025-04-18","Mumbai","Chickenpox")
    assert frozen!=report_features(rows,"2025-04-18","Mumbai","Chickenpox")


def test_metric_zero_actual_volume_is_unavailable():
    assert demand_metrics([0,0],[1,2])["wape"] is None
    assert demand_metrics([100,200],[110,180])["wape"]==10


def test_missing_assets_do_not_fabricate_outbreaks_or_forecasts(demo_settings,tmp_path):
    service=DiseaseDemandService(PharmaShieldDataService(demo_settings),tmp_path)
    data=service.response("Mumbai","Chickenpox")
    assert data["events"]==[] and data["forecasts"]==[]
    assert data["summary"]["selected_reported_cases"] is None
    assert data["warnings"]
    assert all(row["reported_event_cases"] is None for row in data["history"])


def test_live_mode_never_fetches_cloud_tables(demo_settings,monkeypatch):
    data=PharmaShieldDataService(replace(demo_settings,data_mode_setting="live"))
    def forbidden(*args,**kwargs):raise AssertionError("No SQL in disease research page")
    monkeypatch.setattr(data.db,"fetch_table_rows",forbidden)
    service=DiseaseDemandService(data)
    assert service.response()["forecasts"]==[]


def test_api_rejects_unknown_filter_values(demo_client):
    assert demo_client.get('/api/disease-demand?region=Delhi').status_code==422
    assert demo_client.get('/api/disease-demand?disease=InventedDisease').status_code==422
    assert demo_client.get('/api/disease-demand?medicine=MED-999').status_code==422
    response=demo_client.get('/api/disease-demand?region=Bengaluru&disease=Tuberculosis')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()['summary']['selected_reported_cases'] is None


def test_disease_endpoint_requires_hosted_auth(demo_settings):
    settings=replace(demo_settings,require_auth=True,web_username='team',web_password='test-dashboard-password')
    with TestClient(create_app(settings)) as client:
        assert client.get('/api/disease-demand').status_code==401


def test_real_assets_are_factual_and_generic_names_are_explicitly_demo_assigned():
    root=Path(__file__).resolve().parents[1]/'app/data'
    bundle=json.loads((root/'idsp_outbreaks.json').read_text())
    observations=bundle['observations']
    cases={row['event_id']:row['reported_cases'] for row in observations}
    assert cases['MH/MBS/2025/16/691']==17
    assert cases['TL/HYD/2025/23/989']==92
    assert cases['KN/BEN/2025/48/2131']==26
    assert all(row['data_origin']=='official_idsp' and row['source_url'].startswith('https://idsp.mohfw.gov.in/') for row in observations)
    catalogue=json.loads((root/'disease_medicines.json').read_text())
    assert catalogue['medicines']
    assert all(row['sales_origin']=='synthetic' and row['sku_origin']=='synthetic_assignment' and not row['clinical_mapping_verified'] for row in catalogue['medicines'])


def test_stale_source_signature_blocks_predictions(snapshot_settings,tmp_path):
    for filename,payload in [('idsp_outbreaks.json',{'format_version':1,'year':2025,'observations':[]}),('disease_medicines.json',{'format_version':1,'medicines':[]}),('disease_model.json',{'format_version':1,'outbreak_signature':'stale','catalogue_signature':'stale','forecasts':[]})]:
        (tmp_path/filename).write_text(json.dumps(payload))
    service=DiseaseDemandService(PharmaShieldDataService(snapshot_settings),tmp_path)
    assert not service.valid_model
    assert any('source signatures' in warning for warning in service.response()['warnings'])


def test_saved_experiment_has_finite_forecasts_and_does_not_promote():
    import math
    root=Path(__file__).resolve().parents[1]/'app/data'
    model=json.loads((root/'disease_model.json').read_text())
    assert model['evaluation']['production_ready'] is False
    assert len(model['evaluation']['origins'])==7
    assert all(math.isfinite(row[key]) and row[key]>=0 for row in model['forecasts'] for key in ['sales_only_units','outbreak_context_units'])
    assert all(row['preferred_in_simulation']=='sales_only' and not row['material_improvement'] for row in model['metrics'])
    assert all(not row['production_ready'] for row in model['metrics'])
    assert model['outbreak_signature']==signature(json.loads((root/'idsp_outbreaks.json').read_text()))
    assert model['catalogue_signature']==signature(json.loads((root/'disease_medicines.json').read_text()))


def test_real_assets_source_after_forecast_origin_is_not_used(snapshot_settings,tmp_path):
    source=Path(__file__).resolve().parents[1]/'app/data'
    outbreak=json.loads((source/'idsp_outbreaks.json').read_text())
    catalogue=json.loads((source/'disease_medicines.json').read_text())
    dataset=json.loads(snapshot_settings.snapshot_file.read_text())
    model={'format_version':1,'reference_date':'2025-12-31','outbreak_signature':signature(outbreak),'catalogue_signature':signature(catalogue),
           'source_sales_signature':signature(dataset['tables']['pharmashield.silver.sales']['rows']),
           'forecasts':[{'region':'Bengaluru','disease':'Acute diarrhoeal disease','medicine_id':catalogue['medicines'][0]['medicine_id'],'date':'2026-01-01','sales_only_units':100,'outbreak_context_units':120}]}
    for name,payload in [('idsp_outbreaks.json',outbreak),('disease_medicines.json',catalogue),('disease_model.json',model)]:
        (tmp_path/name).write_text(json.dumps(payload))
    service=DiseaseDemandService(PharmaShieldDataService(snapshot_settings),tmp_path)
    assert service.valid_model
    data=service.response('Bengaluru','Acute diarrhoeal disease')
    assert data['status']=='not_available_at_forecast_origin'
    assert data['summary']['selected_reported_cases']==26 and data['forecasts']==[]
