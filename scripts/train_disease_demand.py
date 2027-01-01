"""Local research experiment: synthetic medicine sales + real reported outbreaks.

Trains a sales-only XGBoost comparator and outbreak-context XGBoost challengers.
No cloud compute, registered-model changes, or website-triggered training.
Only factual provenance, metrics and precomputed forecasts ship to the website.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.disease_features import REGIONS, signature, report_features, demand_metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=ROOT/"snapshots/pharmashield.json")
    parser.add_argument("--outbreaks", type=Path, default=ROOT/"backend/app/data/idsp_outbreaks.json")
    parser.add_argument("--catalogue", type=Path, default=ROOT/"backend/app/data/disease_medicines.json")
    parser.add_argument("--output", type=Path, default=ROOT/"backend/app/data/disease_model.json")
    parser.add_argument("--models-dir", type=Path, default=ROOT/"local_evidence/disease-models")
    args = parser.parse_args()
    import numpy as np
    from xgboost import XGBRegressor
    import xgboost, platform, hashlib
    snapshot = json.loads(args.snapshot.read_text())
    outbreak = json.loads(args.outbreaks.read_text()); catalogue = json.loads(args.catalogue.read_text())
    table = snapshot["tables"][snapshot["catalog"]+".silver.sales"]
    raw = table["rows"]
    original_ids = sorted({r["medicine_id"] for r in raw})
    medicines = catalogue["medicines"]
    assert len(medicines) <= len(original_ids)
    sku_map = {original: med["medicine_id"] for original,med in zip(original_ids,medicines)}
    dates = sorted({r["sales_date"][:10] for r in raw})
    assert len(dates) >= 180 and dates[-1] == snapshot["reference_date"]
    assert dates == [(date.fromisoformat(dates[0])+timedelta(days=i)).isoformat() for i in range(len(dates))]
    history = defaultdict(dict)
    for row in raw:
        if row["medicine_id"] not in sku_map: continue
        med, region, day = sku_map[row["medicine_id"]], row["region"], row["sales_date"][:10]
        value = float(row["quantity"])
        assert np.isfinite(value) and value >= 0 and day not in history[(med,region)]
        history[(med,region)][day] = value
    assert all(set(values)==set(dates) for values in history.values())
    keys = sorted(history)
    med_ids = sorted({med for med,_ in keys}); regions = list(REGIONS)
    def base_features(med,region,day,values):
        t=date.fromisoformat(day)
        prior=[values[(t-timedelta(days=i)).isoformat()] for i in range(1,8)]
        return [int(med==m) for m in med_ids]+[int(region==r) for r in regions]+[prior[0],prior[-1],sum(prior)/7,t.month,t.weekday()]
    observations=outbreak["observations"]
    diseases=sorted({r["disease"] for r in observations})
    base_x=[]; target=[]; row_meta=[]
    for day in dates[7:]:
        for med,region in keys:
            base_x.append(base_features(med,region,day,history[(med,region)]))
            target.append(history[(med,region)][day]); row_meta.append((med,region,day))
    base_x=np.asarray(base_x,dtype=float); target=np.asarray(target)
    extra={d:np.asarray([report_features(observations,day,region,d) for _,region,day in row_meta]) for d in diseases}
    def fit(x,mask):
        model=XGBRegressor(n_estimators=150,max_depth=4,learning_rate=.05,random_state=42,n_jobs=2,objective="reg:squarederror",tree_method="hist")
        model.fit(x[mask],target[mask]);return model
    def predict_path(model,origin,disease=None):
        working={key:{day:value for day,value in values.items() if day<=origin} for key,values in history.items()}
        result=[]
        for offset in range(1,8):
            day=(date.fromisoformat(origin)+timedelta(days=offset)).isoformat()
            vectors=[]
            for med,region in keys:
                values=base_features(med,region,day,working[(med,region)])
                if disease:values+=report_features(observations,day,region,disease,origin)
                vectors.append(values)
            predictions=np.maximum(0,model.predict(np.asarray(vectors)))
            assert np.isfinite(predictions).all()
            for (med,region),prediction in zip(keys,predictions):
                value=float(prediction);working[(med,region)][day]=value
                result.append({"medicine_id":med,"region":region,"date":day,"predicted_units":round(value,3)})
        return result
    # Fixed nonoverlapping seven-day evaluation windows, chosen before fitting.
    origin_indices=list(range(max(120,len(dates)-183),len(dates)-7,28))
    evaluations={d:[] for d in diseases}; exposure_counts={d:0 for d in diseases}
    for index in origin_indices:
        origin=dates[index];mask=np.asarray([day<=origin for _,_,day in row_meta])
        baseline=fit(base_x,mask);baseline_rows=predict_path(baseline,origin)
        for disease in diseases:
            model=fit(np.column_stack([base_x,extra[disease]]),mask)
            predicted=predict_path(model,origin,disease)
            for a,b in zip(baseline_rows,predicted):
                actual=history[(a['medicine_id'],a['region'])][a['date']]
                exposures=report_features(observations,a['date'],a['region'],disease,origin)
                exposed=exposures[2]>0
                exposure_counts[disease]+=int(exposed)
                evaluations[disease].append({**a,'actual':actual,'baseline':a['predicted_units'],'augmented':b['predicted_units'],'exposed':exposed,'origin':origin})
        print('Completed recursive evaluation origin',origin,flush=True)
    mask=np.ones(len(target),dtype=bool);final_base=fit(base_x,mask)
    args.models_dir.mkdir(parents=True,exist_ok=True)
    final_base.save_model(args.models_dir/'sales_only.ubj')
    baseline_future=predict_path(final_base,dates[-1]);forecasts=[];metrics=[]
    for disease in diseases:
        final=fit(np.column_stack([base_x,extra[disease]]),mask)
        filename=''.join(c.lower() if c.isalnum() else '_' for c in disease)+'.ubj'
        final.save_model(args.models_dir/filename)
        future=predict_path(final,dates[-1],disease)
        rows=evaluations[disease]
        base=demand_metrics([r['actual'] for r in rows],[r['baseline'] for r in rows])
        augmented=demand_metrics([r['actual'] for r in rows],[r['augmented'] for r in rows])
        by_region=[]
        for region in regions:
            selected=[r for r in rows if r['region']==region]
            by_region.append({'region':region,'baseline':demand_metrics([r['actual'] for r in selected],[r['baseline'] for r in selected]),
                              'augmented':demand_metrics([r['actual'] for r in selected],[r['augmented'] for r in selected]),
                              'exposed_evaluation_rows':sum(r['exposed'] for r in selected)})
        improvement=100*(base['wape']-augmented['wape'])/base['wape'] if base['wape'] else None
        metrics.append({'disease':disease,'baseline':base,'augmented':augmented,'by_region':by_region,'improvement_pct':round(improvement,3) if improvement is not None else None,
                        'minimum_material_improvement_pct':5,'material_improvement':bool(improvement is not None and improvement>=5),
                        'preferred_in_simulation':'outbreak_context' if improvement is not None and improvement>=5 else 'sales_only',
                        'unique_source_events':len({r['event_id'] for r in observations if r['disease']==disease}),
                        'unique_source_events_available_at_origin':len({r['event_id'] for r in observations if r['disease']==disease and r['assumed_available_at']<=dates[-1]}),
                        'exposed_evaluation_rows':exposure_counts[disease],'production_ready':False})
        forecasts.extend([{**row,'disease':disease,'sales_only_units':base_row['predicted_units'],'outbreak_context_units':row['predicted_units']} for row,base_row in zip(future,baseline_future)])
    artifact={'format_version':1,'trained_at':datetime.now(timezone.utc).isoformat(),'reference_date':dates[-1],
              'training_start':dates[0],'sales_origin':'synthetic_existing_project_sales','source_sales_signature':signature(raw),
              'outbreak_signature':signature(outbreak),'catalogue_signature':signature(catalogue),
              'sku_assignments':[{'source_medicine_id':old,'demo_medicine_id':new,'assignment_origin':'synthetic'} for old,new in sku_map.items()],
              'rows':len(target),'series':len(keys),'seed':42,'hyperparameters':{'n_estimators':150,'max_depth':4,'learning_rate':.05},
              'trainer_environment':{'python':platform.python_version(),'xgboost':xgboost.__version__,'numpy':np.__version__},
              'local_model_weights':{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(args.models_dir.glob('*.ubj'))},
              'base_features':['medicine_one_hot','region_one_hot','sales_lag_1','sales_lag_7','sales_rolling_mean_7','month','weekday'],
              'outbreak_features':['log_reported_cases_7d','log_reported_cases_28d','recent_unique_reported_events_28d','any_prior_report_flag'],
              'evaluation':{'kind':'nonoverlapping_rolling_origin_recursive_7_day','origins':[dates[i] for i in origin_indices],
                            'clinical_mapping_verified':False,'production_ready':False,'future_report_policy':'No new reports after each forecast origin; observed reporting signals may decay.'},
              'metrics':metrics,'forecasts':forecasts,
              'limitations':['Synthetic sales have no measured relationship to real outbreaks. Scores test an experimental pipeline, not real-world sales accuracy.',
                             'Generic names are official; assignment to demo SKUs and sales histories is fictional. No clinical medicine recommendation is inferred.',
                             'Reported outbreaks are incomplete surveillance observations, not total city incidence. Missing mentions are not zero cases.',
                             outbreak['availability_policy'],'Three selected districts have very sparse event support. No model registry alias or existing forecast table is changed.']}
    args.output.write_text(json.dumps(artifact,indent=2,allow_nan=False))
    print(json.dumps({'models_trained':len(origin_indices)*(1+len(diseases))+1+len(diseases),'diseases':diseases,'forecast_rows':len(forecasts),'metrics':metrics}),flush=True)


if __name__=='__main__':main()
