"""Chronological, leakage-aware model selection and split-conformal calibration."""
from __future__ import annotations
import math
import time
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from .config import NUM,CAT,FEATURES,SEED

def split_data(df:pd.DataFrame) -> dict[str,pd.DataFrame]:
    ordered = df.sort_values(["posted_at","id"]).copy()
    day = ordered["posted_at"].str[:10]
    days = sorted(day.unique())
    if len(days)<8 or len(df)<100:
        raise ValueError("Training requires at least 100 clean records spanning at least eight posting dates.")
    # Split on entire calendar days, never on rows within a date.
    a,b,c = [max(1, int(len(days)*p)) for p in (.55,.70,.85)]
    if not 0<a<b<c<len(days): raise ValueError("Insufficient distinct dates to split.")
    parts = {"train":ordered[day<days[a]],"validation":ordered[(day>=days[a])&(day<days[b])],
             "calibration":ordered[(day>=days[b])&(day<days[c])],"test":ordered[day>=days[c]]}
    if min(map(len,parts.values()))<10: raise ValueError("Not enough rows in every chronological partition.")
    return parts

def prep(kind:str):
    cat = (OneHotEncoder(handle_unknown="ignore",min_frequency=4) if kind=="linear"
           else OrdinalEncoder(handle_unknown="use_encoded_value",unknown_value=-1,max_categories=100))
    return ColumnTransformer([("num",StandardScaler() if kind=="linear" else "passthrough",NUM),("cat",cat,CAT)])

def candidates():
    return {
        "Median baseline":Pipeline([("prep",prep("tree")),("regressor",DummyRegressor(strategy="median"))]),
        "Ridge regression":Pipeline([("prep",prep("linear")),("regressor",Ridge(alpha=10.0))]),
        "Random forest":Pipeline([("prep",prep("tree")),("regressor",RandomForestRegressor(n_estimators=70,max_depth=18,min_samples_leaf=5,n_jobs=2,random_state=SEED))]),
        "Histogram gradient boosting":Pipeline([("prep",prep("tree")),("regressor",HistGradientBoostingRegressor(max_iter=180,max_leaf_nodes=31,learning_rate=.09, l2_regularization=1,random_state=SEED,categorical_features=[False]*len(NUM)+[True]*len(CAT)))])
    }

def predictions(model, frame):
    return np.maximum(0,model.predict(frame[FEATURES]))

def metrics(y,p):
    return {"mae":round(float(mean_absolute_error(y,p)),2),"rmse":round(float(math.sqrt(mean_squared_error(y,p))),2),
            "r2":round(float(r2_score(y,p)),4),"n":len(y)}

def radius_for(residuals:np.ndarray,coverage=.9):
    if len(residuals)<10: raise ValueError("At least 10 calibration rows needed.")
    idx=min(len(residuals)-1,math.ceil((len(residuals)+1)*coverage)-1)
    return float(np.sort(residuals)[idx])

ANOMALY_LABEL = "Possible price anomaly — verify"
PRICE_BANDS = [(0,10000,"Under $10k"),(10000,20000,"$10k–$20k"),(20000,40000,"$20k–$40k"),(40000,float("inf"),"$40k+")]
def estimate_band(value:float):
    return next(label for lo,hi,label in PRICE_BANDS if lo<=value<hi)

def calibrate(y, predicted, min_rows=100):
    """Use predicted, not actual, price at inference to choose a calibration stratum."""
    residuals=np.abs(np.asarray(y)-predicted)
    global_radius=radius_for(residuals)
    bands={}
    for lo,hi,label in PRICE_BANDS:
        mask=(predicted>=lo)&(predicted<hi)
        n=int(mask.sum())
        bands[label]={"n":n,"radius_usd":radius_for(residuals[mask]) if n>=min_rows else global_radius,"global_fallback":n<min_rows}
    return global_radius,bands

def interval_radius(artifact,pred):
    bands=artifact.get("interval_bands",{})
    return bands.get(estimate_band(pred),{}).get("radius_usd",artifact["radius"])

def score_deal(asking:float,estimate:float,radius:float):
    low=max(0,estimate-radius); high=estimate+radius
    # 50 is centered; reach 75/25 at interval boundary, saturate outside.
    score=round(max(0,min(100,50+25*(estimate-asking)/max(radius,1))))
    category="Potentially undervalued" if asking<low else "Potentially overpriced" if asking>high else "Within estimate range"
    # Extremely different prices may be deposits, damaged vehicles or incorrect input.
    # Suppress ranking rather than calling these confirmed bargains.
    anomaly=(estimate>=5000 and asking<low and asking<.35*estimate) or (estimate>0 and asking>high and asking>3*estimate)
    if anomaly: score=None;category=ANOMALY_LABEL
    return {"estimate":round(estimate),"low":round(low),"high":round(high),"deal_score":score,
            "deal_category":category,"difference":round(estimate-asking)}

def evaluate(df:pd.DataFrame, max_train=100000):
    parts=split_data(df)
    tr,va,cal,te=[parts[k] for k in ("train","validation","calibration","test")]
    fit=tr.sample(n=max_train,random_state=SEED) if len(tr)>max_train else tr
    results={}; trained={}
    for name, model in candidates().items():
        t=time.perf_counter(); model.fit(fit[FEATURES],fit.price)
        p=predictions(model,va)
        results[name]={**metrics(va.price,p),"fit_seconds":round(time.perf_counter()-t,3)}
        trained[name]=model
    chosen=min(results,key=lambda n:results[n]["mae"])
    model=trained[chosen]
    radius,bands=calibrate(cal.price.to_numpy(),predictions(model,cal))
    pr=predictions(model,te)
    radii=np.array([bands[estimate_band(float(p))]["radius_usd"] for p in pr])
    actual=te.price.to_numpy()
    covered=np.abs(actual-pr)<=radii
    band_report={}
    for lo,hi,label in PRICE_BANDS:
        mask=(pr>=lo)&(pr<hi)
        band_report[label]={**bands[label],"radius_usd":round(bands[label]["radius_usd"],2),
                            "test_rows":int(mask.sum()),"test_coverage":round(float(covered[mask].mean()),4) if mask.any() else None}
    report={"selected_model":chosen,"selection_metric":"validation MAE","validation":results,
            "test":metrics(te.price,pr),"interval":{"nominal_coverage":.9,"radius_usd":round(radius,2),
            "observed_test_coverage":round(float(covered.mean()),4),
            "method":"Predicted-price-band split conformal; global fallback for <100 calibration records",
            "global_test_coverage_reference":round(float(np.mean(np.abs(actual-pr)<=radius)),4),
            "bands":band_report},
            "splits":{k:{"rows":len(v),"first":v.posted_at.min(),"last":v.posted_at.max()} for k,v in parts.items()},
            "train_used":len(fit),"seed":SEED,"target":"historical USD asking price"}
    errors=te[["make","year","mileage","price"]].copy()
    errors["absolute_error"]=np.abs(te.price.to_numpy()-pr)
    errors["covered"]=covered
    errors["price_band"]=pd.cut(errors.price,[0,10000,20000,40000,150001],labels=["<$10k","$10–20k","$20–40k","$40k+"],right=False,include_lowest=True)
    errors["mileage_band"]=pd.cut(errors.mileage,[-1,50000,100000,150000,350001],labels=["0–50k","50–100k","100–150k","150k+"],include_lowest=True)
    errors["year_band"]=pd.cut(errors.year,[1979,1999,2009,2014,2019,2100],labels=["1980–99","2000–09","2010–14","2015–19","2020+"],include_lowest=True)
    report["error_slices"]={}
    for field in ("make","price_band","mileage_band","year_band"):
        groups=errors.groupby(field,observed=True).agg(mae=("absolute_error","mean"),n=("absolute_error","size"),coverage=("covered","mean"))
        report["error_slices"][field]=[{"group":str(k),"mae":round(float(v["mae"]),2),"n":int(v["n"]),"coverage":round(float(v["coverage"]),4)} for k,v in groups.iterrows() if v["n"]>=10]
    refs={n:float(fit[n].median()) for n in NUM}
    refs.update({c:str(fit[c].mode().iloc[0]) for c in CAT})
    support={"year":[int(fit.year.min()),int(fit.year.max())],"mileage":[int(fit.mileage.min()),int(fit.mileage.max())],
             "makes_models":sorted(set(zip(fit.make,fit.model)))}
    artifact={"model":model,"name":chosen,"radius":radius,"interval_bands":bands,"reference":refs,"support":support,"report":report}
    valuations=[]
    for listing_id,ask,pred,r in zip(te.id,te.price,pr,radii):
        valuations.append({"id":listing_id,**score_deal(float(ask),float(pred),float(r))})
    return artifact,report,pd.DataFrame(valuations)

def estimate(artifact, values:dict, asking=None):
    row=pd.DataFrame([{k:values[k] for k in FEATURES}])
    pred=float(predictions(artifact["model"],row)[0]); radius=interval_radius(artifact,pred)
    factors=[]
    # Compare to one changed input at a time. No causal interpretation or additive claim.
    alternatives=[]
    for key in ["year","mileage","transmission","drive","condition","title_status","state"]:
        alternative=pd.DataFrame([{**values,key:artifact["reference"][key]}])[FEATURES]
        alternatives.append(alternative)
    for key,alt in zip(["year","mileage","transmission","drive","condition","title_status","state"],predictions(artifact["model"],pd.concat(alternatives,ignore_index=True))):
        factors.append({"feature":key,"reference":artifact["reference"][key],"difference":round(pred-float(alt))})
    factors=sorted(factors,key=lambda x:abs(x["difference"]),reverse=True)[:4]
    warnings=["Historical asking-price estimate, not current market value or verified transaction price."]
    support=artifact["support"]
    if (values["make"],values["model"]) not in support["makes_models"]:
        warnings.append("This make/model pair was not observed in training. Estimate may be unreliable.")
    for key in NUM:
        if not support[key][0]<=values[key]<=support[key][1]:
            warnings.append(f"{key.title()} is outside the training range.")
    result={"estimate":round(pred),"low":round(max(0,pred-radius)),"high":round(pred+radius),
            "model":artifact["name"],"factors":factors,"warnings":warnings,
            "interval_band":estimate_band(pred),"interval_radius":round(radius)}
    if asking is not None:
        result.update(score_deal(asking,pred,radius))
        if result["deal_score"] is None:
            warnings.append("The asking price is unusually far from the prediction. It may be a deposit, inaccurate input, or an atypical vehicle; verify the full price and condition before relying on it.")
    return result
